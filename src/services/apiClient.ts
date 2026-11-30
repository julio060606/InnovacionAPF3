/**
 * Cliente de Integración API - Sistema de Inventario Inteligente Tiendas 3A (PROY)
 * Conecta el MVP (React/Vite en Vercel) con el Backend de Machine Learning (Flask en Render)
 * y la Base de Datos Cloud (Supabase PostgreSQL).
 */

import type { EngineSettings, Movement, MovementType, Product, PurchaseOrder, SalesHistory } from '@/domain/types';

export interface MLPredictionRequest {
  sku: string;
  producto_id: string;
  precio: number;
  costo: number;
  stock_actual: number;
  capacidad_gondola?: number;
  pack_size: number;
  categoria_id: string;
  lead_time_dias: number;
  lag_1d: number;
  lag_7d: number;
  media_movil_7d?: number;
  media_movil_14d?: number;
  std_movil_7d?: number;
  dia_semana?: number;
  es_fin_de_semana?: number;
  es_quincena?: number;
  es_feriado?: number;
  nivel_servicio?: number;
  umbral_riesgo_alto?: number;
  umbral_riesgo_medio?: number;
  simulate_failure?: boolean;
  persist_log?: boolean;
}

export interface MLPredictionResponse {
  sku: string;
  producto_id: string;
  demanda_predicha_dia: number;
  demanda_predicha_semana: number;
  stock_seguridad_ss: number;
  punto_reorden_rop: number;
  stock_actual: number;
  dias_cobertura: number;
  probabilidad_quiebre: number;
  riesgo: 'critico' | 'alto' | 'medio' | 'bajo';
  estado_alerta: string;
  requiere_orden: boolean;
  pedido_sugerido_bultos: number;
  pedido_sugerido_unidades: number;
  costo_pedido_estimado: number;
  umbral_aplicado?: {
    nivel_servicio: number;
    umbral_riesgo_alto: number;
    umbral_riesgo_medio: number;
  };
  degraded: boolean;
  degradation_reason?: string | null;
  fallback_rule?: string | null;
  business_explanation: string;
  recommended_action: string;
  modelo: string;
  model_version: string;
  model_sha256?: string;
  mape_modelo: number | null;
  r2_modelo?: number | null;
  prediction_logged?: boolean;
  prediction_log_id?: number | null;
  timestamp: string;
}

export type MLPredictCallResult =
  | { ok: true; data: MLPredictionResponse }
  | { ok: false; kind: 'validation'; status: number; message: string; details: string[] }
  | { ok: false; kind: 'degraded'; status: number; data?: MLPredictionResponse; message: string }
  | { ok: false; kind: 'network'; message: string };

export interface PredictionLogRecord {
  id: number;
  fecha_calculo: string;
  created_at: string;
  producto_id: string;
  sku?: string;
  producto_nombre?: string;
  input_payload?: Record<string, unknown> | null;
  demanda_predicha_dia?: number | null;
  demanda_predicha_7d: number;
  probabilidad_quiebre: number;
  riesgo: string;
  pedido_sugerido_bultos: number;
  pedido_sugerido_unidades: number;
  umbral_aplicado?: number | null;
  degradado?: boolean;
  motivo_degradacion?: string | null;
  accion_negocio?: string | null;
  modelo_version: string;
  mape_backtest?: number | null;
  origen: string;
}

export interface ClusterSummary {
  cluster_id: number;
  nombre: string;
  cantidad_skus: number;
  demanda_media_prom: number;
  volatilidad_cv_prom: number;
  precio_prom: number;
  margen_pct_prom: number;
  ratio_fds_prom: number;
  accion_negocio: string;
  skus_ejemplo: string[];
}

export interface ClusteringResponse {
  algoritmo: string;
  k_seleccionado: number;
  silhouette_score: number;
  davies_bouldin_index: number;
  trazabilidad_apf1: string;
  clusters: ClusterSummary[];
}

export interface BackendHealth {
  status: string;
  service: string;
  model_loaded: boolean;
  model_algorithm: string;
  model_version: string;
  model_sha256?: string;
  trained_at?: string;
  metrics_test?: { rmse: number; mae: number; r2: number; mape: number };
  database_connected: boolean;
  timestamp: string;
}

const FERIADOS_PERU_2026 = new Set([
  '2026-07-28', '2026-07-29', '2026-08-06', '2026-08-30',
  '2026-10-08', '2026-11-01', '2026-12-08', '2026-12-09', '2026-12-25',
]);

function resolveApiBaseUrl(): string {
  const envUrl = (import.meta.env.VITE_API_URL || '').trim();
  if (envUrl) {
    let clean = envUrl.replace(/\/+$/, '');
    if (typeof window !== 'undefined' && window.location.protocol === 'https:' && clean.startsWith('http://')) {
      clean = clean.replace(/^http:\/\//, 'https://');
    }
    return clean;
  }
  if (typeof window !== 'undefined') {
    const host = window.location.hostname;
    if (host !== 'localhost' && host !== '127.0.0.1') {
      return '';
    }
  }
  return 'http://localhost:5000';
}

export const API_BASE_URL = resolveApiBaseUrl();

/** Construye el payload estándar del Contrato de Integración PROY a partir de un producto e historial. */
export function buildMLPayloadFromProduct(
  p: Product,
  historyPoints: { date: string; units: number }[],
  nowTs: number,
  settings?: Partial<EngineSettings>,
  overrideStock?: number,
): MLPredictionRequest {
  const units = historyPoints.map((x) => x.units);
  const lag1 = units.length > 0 ? units[units.length - 1] : 15;
  const lag7 = units.length >= 7 ? units[units.length - 7] : lag1;
  const last7 = units.slice(-7);
  const last14 = units.slice(-14);
  const avg7 = last7.length ? last7.reduce((a, b) => a + b, 0) / last7.length : lag1;
  const avg14 = last14.length ? last14.reduce((a, b) => a + b, 0) / last14.length : avg7;
  const variance =
    last7.length > 1 ? last7.reduce((s, v) => s + (v - avg7) ** 2, 0) / (last7.length - 1) : 0;
  const std7 = Math.max(1.0, Math.sqrt(variance) || avg7 * 0.15);

  const nowD = new Date(nowTs);
  const dow = (nowD.getDay() + 6) % 7; // 0=Lun .. 6=Dom
  const dateStr = nowD.toISOString().slice(0, 10);

  return {
    sku: p.sku,
    producto_id: p.id,
    precio: p.price,
    costo: p.cost,
    stock_actual: overrideStock !== undefined ? overrideStock : Number((p.stockGondola + p.stockAlmacen).toFixed(2)),
    capacidad_gondola: p.gondolaCapacity,
    pack_size: p.packSize,
    categoria_id: p.categoryId,
    lead_time_dias: p.leadTimeDays,
    lag_1d: Number(lag1.toFixed(2)),
    lag_7d: Number(lag7.toFixed(2)),
    media_movil_7d: Number(avg7.toFixed(2)),
    media_movil_14d: Number(avg14.toFixed(2)),
    std_movil_7d: Number(std7.toFixed(2)),
    dia_semana: dow,
    es_fin_de_semana: [4, 5, 6].includes(dow) ? 1 : 0,
    es_quincena: [15, 16, 30, 31, 1].includes(nowD.getDate()) ? 1 : 0,
    es_feriado: FERIADOS_PERU_2026.has(dateStr) ? 1 : 0,
    nivel_servicio: settings?.serviceLevel ?? 0.95,
  };
}

/** Verifica disponibilidad del backend Flask / Render */
export async function checkBackendHealth(timeoutMs = 35000): Promise<BackendHealth | null> {
  try {
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), timeoutMs);
    const res = await fetch(`${API_BASE_URL}/api/health`, {
      method: 'GET',
      headers: { Accept: 'application/json' },
      signal: controller.signal,
    });
    clearTimeout(timeoutId);
    if (!res.ok) return null;
    return await res.json();
  } catch {
    return null;
  }
}

/**
 * Ejecuta inferencia en vivo con manejo estructurado de:
 *  - Éxito normal (200) y fuera de rango / degradado (200 con degraded=true)
 *  - Error de validación de entrada (400 con lista de detalles claros)
 *  - Servicio de inferencia no disponible (503 con regla de respaldo)
 *  - Caída de red / timeout (network)
 */
export async function predictWithMLDetailed(
  payload: MLPredictionRequest,
  onSlowWakeup?: (isWaking: boolean) => void,
): Promise<MLPredictCallResult> {
  const controller = new AbortController();
  const slowWakeupTimer = setTimeout(() => onSlowWakeup?.(true), 2500);
  const timeoutId = setTimeout(() => controller.abort(), 45000);

  try {
    const res = await fetch(`${API_BASE_URL}/api/predict`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal: controller.signal,
    });
    clearTimeout(slowWakeupTimer);
    clearTimeout(timeoutId);
    onSlowWakeup?.(false);

    const body = await res.json().catch(() => null);

    if (res.status === 400) {
      return {
        ok: false,
        kind: 'validation',
        status: 400,
        message: body?.user_message || body?.error || 'Entrada inválida rechazada por el servidor.',
        details: Array.isArray(body?.details) ? body.details : [body?.error || 'Revisa los valores ingresados.'],
      };
    }

    if (res.status === 503 && body?.degraded) {
      return {
        ok: false,
        kind: 'degraded',
        status: 503,
        data: body as MLPredictionResponse,
        message: body.business_explanation || 'El servicio de inferencia ML no está disponible. Se activó el modo degradado.',
      };
    }

    if (!res.ok || !body) {
      return {
        ok: false,
        kind: 'degraded',
        status: res.status,
        message: body?.error || `El servidor respondió con estado HTTP ${res.status}. Operando en modo degradado.`,
      };
    }

    return { ok: true, data: body as MLPredictionResponse };
  } catch (err: any) {
    clearTimeout(slowWakeupTimer);
    clearTimeout(timeoutId);
    onSlowWakeup?.(false);
    return {
      ok: false,
      kind: 'network',
      message:
        err?.name === 'AbortError'
          ? 'Tiempo de espera excedido al consultar el servicio de inferencia ML. Aplicando regla local de respaldo.'
          : 'No se pudo conectar con el servicio de inferencia ML. Aplicando regla local de respaldo.',
    };
  }
}

/** Wrapper compatible que retorna el response directo o null en error. */
export async function predictWithML(
  payload: MLPredictionRequest,
  onSlowWakeup?: (isWaking: boolean) => void,
): Promise<MLPredictionResponse | null> {
  const res = await predictWithMLDetailed(payload, onSlowWakeup);
  if (res.ok) return res.data;
  if (res.kind === 'degraded' && res.data) return res.data;
  return null;
}

/** Inferencia por lote real en servidor para los 33 SKUs del MVP. */
export async function predictBatchWithML(
  items: MLPredictionRequest[],
  timeoutMs = 35000,
): Promise<{ predictions: MLPredictionResponse[]; model_version: string; degraded: boolean } | null> {
  try {
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), timeoutMs);
    const res = await fetch(`${API_BASE_URL}/api/predict/batch`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ items }),
      signal: controller.signal,
    });
    clearTimeout(timeoutId);
    if (!res.ok) return null;
    const data = await res.json();
    return {
      predictions: Array.isArray(data.predictions) ? data.predictions : [],
      model_version: String(data.model_version || 'PROY'),
      degraded: Boolean(data.degraded),
    };
  } catch {
    return null;
  }
}

/** Consulta el log auditable de predicciones registradas en Supabase */
export async function fetchPredictionLogs(limit = 20): Promise<PredictionLogRecord[] | null> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/predictions?limit=${limit}`);
    if (!res.ok) return null;
    return await res.json();
  } catch {
    return null;
  }
}

/** Consulta la segmentación K-Means de los 33 SKUs (Extensión Sesión 16) */
export async function fetchClustersFromBackend(): Promise<ClusteringResponse | null> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/clusters`);
    if (!res.ok) return null;
    return await res.json();
  } catch {
    return null;
  }
}

/** Guarda un movimiento en Supabase mediante la API */
export async function persistMovement(movement: {
  id: string;
  ts: number;
  productId: string;
  type: string;
  qty: number;
  user: string;
  reason?: string;
  amount?: number;
  gondolaAfter: number;
  almacenAfter: number;
  lostQty?: number;
}): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/movements`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(movement),
    });
    return res.ok;
  } catch {
    return false;
  }
}

/** Consulta los 33 productos desde Supabase */
export async function fetchProductsFromBackend(): Promise<Product[] | null> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/products`);
    if (!res.ok) return null;
    const rawList: any[] = await res.json();
    return rawList.map((p) => ({
      id: String(p.id),
      sku: String(p.sku),
      barcode: String(p.codigo_barras || ''),
      name: String(p.nombre),
      categoryId: String(p.categoria_id),
      unit: (p.unidad === 'kg' ? 'kg' : 'un') as 'kg' | 'un',
      price: Number(p.precio),
      cost: Number(p.costo),
      stockGondola: Number(p.stock_gondola),
      stockAlmacen: Number(p.stock_almacen),
      gondolaCapacity: Number(p.capacidad_gondola || 30),
      packSize: Number(p.pack_size || 1),
      packLabel: String(p.pack_label || 'bulto'),
      leadTimeDays: Number(p.lead_time_dias || 1),
      location: String(p.ubicacion || 'Góndola'),
      abc: (p.abc || 'B') as 'A' | 'B' | 'C',
      emoji: String(p.emoji || '📦'),
    }));
  } catch {
    return null;
  }
}

/** Consulta los movimientos del Kardex desde Supabase */
export async function fetchMovementsFromBackend(): Promise<Movement[] | null> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/movements`);
    if (!res.ok) return null;
    const rawList: any[] = await res.json();
    return rawList.map((m) => ({
      id: String(m.id),
      ts: Number(m.ts || Date.now()),
      productId: String(m.producto_id),
      type: (m.tipo || 'VENTA') as MovementType,
      qty: Number(m.cantidad),
      user: String(m.usuario || 'Colaborador 3A'),
      reason: m.motivo ? String(m.motivo) : undefined,
      amount: m.monto !== null && m.monto !== undefined ? Number(m.monto) : undefined,
      gondolaAfter: Number(m.gondola_despues || 0),
      almacenAfter: Number(m.almacen_despues || 0),
    }));
  } catch {
    return null;
  }
}

/** Consulta el historial de 90 días de ventas desde Supabase */
export async function fetchSalesHistoryFromBackend(): Promise<SalesHistory | null> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/sales`);
    if (!res.ok) return null;
    const data = await res.json();
    return data.history as SalesHistory;
  } catch {
    return null;
  }
}

/** Consulta las órdenes de compra persistidas en Supabase */
export async function fetchOrdersFromBackend(): Promise<PurchaseOrder[] | null> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/orders`);
    if (!res.ok) return null;
    const rawList: any[] = await res.json();
    return rawList.map((o) => ({
      id: String(o.id),
      productId: String(o.producto_id),
      qty: Number(o.cantidad),
      createdTs: o.created_at ? new Date(o.created_at).getTime() : Date.now(),
      etaDate: String(o.fecha_entrega_esperada || '').slice(0, 10),
      status: (o.estado === 'recibido' || o.estado === 'cancelado' ? o.estado : 'pendiente') as PurchaseOrder['status'],
    }));
  } catch {
    return null;
  }
}

/** Persiste nuevas órdenes de compra en Supabase */
export async function createOrdersInBackend(
  items: { id?: string; productId: string; qty: number; etaDate?: string }[],
): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/orders`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ items }),
    });
    return res.ok;
  } catch {
    return false;
  }
}

/** Actualiza el estado de una orden ('recibido' | 'cancelado') en Supabase */
export async function updateOrderStatusInBackend(
  orderId: string,
  status: 'recibido' | 'cancelado',
): Promise<boolean> {
  try {
    const res = await fetch(`${API_BASE_URL}/api/orders/${encodeURIComponent(orderId)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ status }),
    });
    return res.ok;
  } catch {
    return false;
  }
}

export interface BackendBootstrapData {
  products: Product[];
  movements: Movement[];
  history: SalesHistory;
  orders: PurchaseOrder[] | null;
  todaySales: Record<string, number>;
}

/** Carga coordinada de todo el ecosistema de datos desde el backend + Supabase */
export async function fetchAllBackendData(): Promise<BackendBootstrapData | null> {
  try {
    const [products, movements, history, orders] = await Promise.all([
      fetchProductsFromBackend(),
      fetchMovementsFromBackend(),
      fetchSalesHistoryFromBackend(),
      fetchOrdersFromBackend(),
    ]);

    if (!products || products.length === 0) {
      return null;
    }

    const todaySales: Record<string, number> = {};
    const todayStart = new Date().setHours(0, 0, 0, 0);
    if (movements) {
      for (const m of movements) {
        if (m.type === 'VENTA' && m.ts >= todayStart) {
          todaySales[m.productId] = (todaySales[m.productId] || 0) + m.qty;
        }
      }
    }

    return {
      products,
      movements: movements || [],
      history: history || {},
      orders,
      todaySales,
    };
  } catch {
    return null;
  }
}
