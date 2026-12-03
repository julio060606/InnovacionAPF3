# Sistema de Gestión de Inventario Inteligente y Predicción de Demanda con ML — Tiendas 3A

> **Proyecto:** Proyecto Final Integrado (PROY — Semana 17)  
> **Curso:** Innovación y Transformación Digital (100000TD09) — UTP  
> **Caso de Estudio:** Tiendas 3A — Sede Av. Tantamayo 1032, San Martín de Porres (AJILES PERU S.A.C., RUC 20612232203)  
> **Web en Producción (Vercel):** [https://innovacion-apf-3.vercel.app](https://innovacion-apf-3.vercel.app) *(acceso público directo sin credenciales)*  
> **API Backend ML (Render):** [https://innovacionapf3.onrender.com/api/health](https://innovacionapf3.onrender.com/api/health)  
> **Repositorio:** [https://github.com/julio060606/InnovacionAPF3](https://github.com/julio060606/InnovacionAPF3)  
> **Historial de cambios:** ver [`CHANGELOG.md`](./CHANGELOG.md)

---

## Arquitectura Final Desplegada (Nivel A)

```
┌──────────────────────────────────┐      HTTP/REST (JSON)      ┌───────────────────────────────────────┐
│        Frontend (Vercel)         │ ─────────────────────────> │           Backend (Render)            │
│   React 18 + TypeScript + Vite   │ <───────────────────────── │    Flask REST API + Gunicorn          │
│   Tailwind CSS + Recharts        │  Degradación controlada    │    Python 3.10+ / scikit-learn PROY   │
└──────────────────────────────────┘  si ML cae o sale de rango └───────────────────┬───────────────────┘
                                                                                    │
                                                                   psycopg2-binary  │  TLS / Pooler IPv4
                                                                   (DATABASE_URL)   │
                                                                                    ▼
                                                                ┌───────────────────────────────────────┐
                                                                │       Base de Datos (Supabase)        │
                                                                │       PostgreSQL Relacional           │
                                                                │  productos · ventas · kardex ·        │
                                                                │  ordenes_compra · predicciones_ml     │
                                                                └───────────────────────────────────────┘
```

### Componentes clave del PROY
1. **Corrección y mejora ML (`backend/train_model.py` + `backend/PROY_TD_Grupo3_ML_Innovacion.ipynb`):**
   - **Paso 2a:** Corrección de `GridSearchCV` (uso real de `best_estimator_` en train), gráficos dinámicos, 7 criterios de coherencia automatizados en código y eliminación de credenciales hardcodeadas.
   - **Paso 2b:** 7 nuevas variables derivadas de negocio sin fuga (`shift(1)`), optimización CV MAPE en train y comparación `Línea Base → APF3 Entregado → APF3 Corregido → PROY` sobre la misma partición cronológica (`2026-10-22`, `RANDOM_STATE = 42`). El modelo ganador (**`PROY Extra Trees Regressor`**) reduce el Test MAPE de `15.63%` → **`14.68%`** (`RMSE = 4.45`, `MAE = 2.67`, `R² = 0.925`).
   - **Extensión Sesión 16:** Segmentación de los 33 SKUs con **K-Means** (`k=3`, `Silhouette = 0.3532`, `Davies-Bouldin = 0.7461`) con políticas operativas por clúster.
   - **Versionado auditable y reproducibilidad:** `backend/modelo_demanda_3a.joblib` + `backend/modelo_metadata.json` (fecha, SHA-256, `serialization_env`, rangos válidos y umbrales configurables), `backend/requirements.txt` con versiones exactas (`==`) y scripts del Anexo E (`backend/estimacion_impacto.py`, `backend/sim_quiebres.py`).
2. **Backend Flask (`backend/app.py`):**
   - `GET /api/health` — estado de modelo, versión SHA-256 y conectividad BD.
   - `POST /api/predict` — inferencia en vivo con validación estricta (`HTTP 400`), detección de fuera de rango / caída (`degraded = true` + regla manual de respaldo), explicación en lenguaje de negocio y registro completo en `predicciones_ml`.
   - `POST /api/predict/batch` — inferencia por lote para los 33 SKUs del tablero principal.
   - `GET /api/predictions` — consulta del historial auditable de inferencias (entrada JSONB, salida, probabilidad, versión y fecha/hora).
   - `GET/POST /api/orders` y `PATCH /api/orders/<id>` — persistencia completa de órdenes de compra en Supabase.
   - `GET /api/clusters`, `GET /api/metrics`, `GET /api/errors`, `GET /api/real-validation`.
3. **Frontend Integrado (`src/`):**
   - Sincroniza predicciones de los 33 SKUs desde `/api/predict/batch` y recalcula vía `/api/predict` al registrar cada movimiento en `MovementDialog`.
   - Consola interactiva `MLInferenceDialog` con edición de parámetros, generación directa de pedidos en Supabase, botones de prueba en vivo (**entrada inválida 400**, **fuera de rango OOD** y **servicio caído 503**) y pestaña de auditoría de predicciones en BD.

---

## Ejecución Local (Entorno Limpio)

### 1. Backend & Machine Learning

```bash
cd backend
python -m venv venv
# Windows:
.\venv\Scripts\activate
# Linux/Mac:
# source venv/bin/activate

pip install -r requirements.txt
```

> **Nota para evaluación local:** `train_model.py`, el notebook `PROY_TD_Grupo3_ML_Innovacion.ipynb`, las pruebas de cumplimiento y los endpoints ML (`/api/predict`, `/api/metrics`, `/api/clusters`, `/api/real-validation`) **corren sin configurar `.env` ni base de datos**, ya que leen `backend/data/dataset_ventas_3a.csv` directamente. Por seguridad (Ley N.° 29733), el repositorio y el ZIP no incluyen credenciales reales de Supabase; solo si deseas conectar un PostgreSQL propio en local, copia el archivo de ejemplo:
```bash
copy .env.example .env   # Configura DATABASE_URL con tu cadena PostgreSQL (nunca la subas a Git)
```

#### Entrenar y auditar el pipeline PROY
```bash
python train_model.py
```
Genera/actualiza `modelo_demanda_3a.joblib`, `modelo_metadata.json`, `metricas_modelos.json`, `analisis_errores.json`, `clustering_skus.json`, `validacion_reales.json` y los gráficos en `backend/data/`.

#### Incorporar registros reales anonimizados (Condición 5: mínimo 30 reales)
```bash
# Desde un CSV anonimizado autorizado por la MiPYME (ver backend/data/plantilla_registros_reales_3a.csv):
python import_real_data.py --csv backend/data/mi_archivo_real.csv

# O desde ventas reales capturadas en Supabase (movimientos_kardex con origen='real'):
python import_real_data.py --from-supabase

# Luego re-ejecutar el pipeline para validar los 7/7 criterios y el reporte caso por caso:
python train_model.py
```

#### Iniciar el servidor Flask
```bash
python app.py
```
*(Inicia en `http://localhost:5000`; para ver la web completa conectada a la base de datos en la nube sin configurar `.env` local, acceder a `https://innovacion-apf-3.vercel.app`).*

### 2. Frontend (React + Vite — requiere Node.js 18+)

```bash
npm install
npm run dev
```
*(Inicia en `http://localhost:3000`; `vite.config.ts` redirige `/api` hacia `http://localhost:5000`).*

---

## Pruebas Automatizadas de Cumplimiento PROY

```bash
# 1. Suite completa de cumplimiento Backend, ML, Seguridad y Degradación (no requiere pytest ni BD)
python backend/test_proy_compliance.py

# Alternativa si tiene pytest instalado:
# pytest backend/test_proy_compliance.py -v

# 2. Reproducibilidad del Notebook oficial de inicio a fin
python backend/test_notebook_execution.py

# 3. Pruebas unitarias y build de producción del Frontend
npm test
npm run build
```

---

## Despliegue en la Nube (Render + Vercel)

### Backend en Render
- **Root Directory:** `backend`
- **Build Command:** `pip install -r requirements.txt`
- **Start Command:** `gunicorn app:app`
- **Variables de entorno obligatorias:**
  - `DATABASE_URL`: `postgresql://postgres.[PROJECT-REF]:[PASSWORD]@aws-0-[REGION].pooler.supabase.com:6543/postgres`
  - `DEFAULT_SERVICE_LEVEL`: `0.95`
  - `RISK_THRESHOLD_HIGH`: `0.50`
  - `RISK_THRESHOLD_MEDIUM`: `0.20`

### Frontend en Vercel
- **Framework Preset:** `Vite`
- **Build Command:** `npm run build` · **Output Directory:** `dist`
- **Proxy inverso:** configurado en `vercel.json` hacia la URL pública del backend en Render (o definir `VITE_API_URL`).

---

## Cumplimiento Normativo Verificado en Código

- **Ley N.° 29733 (Protección de Datos Personales):** Sin PII en tablas ni CSV; cero credenciales hardcodeadas en el repositorio (uso estricto de `.env` excluido en `.gitignore`); roles operativos anonimizados (`Colaborador 3A`, `Repositor Turno A`, `Almacén Turno A`).
- **Ley N.° 31814 (Uso de IA en el Perú):** Supervisión humana obligatoria antes de confirmar órdenes de compra, explicabilidad en lenguaje de negocio en pantalla, versión del modelo visible con hash SHA-256 y degradación controlada documentada ante fallos o datos fuera de rango.
