import { createContext, type Dispatch, type ReactNode, useCallback, useContext, useEffect, useMemo, useReducer, useState } from 'react';
import { Loader2, RefreshCw, AlertTriangle, ShieldAlert } from 'lucide-react';
import { CATEGORIES } from '@/data/catalog';
import type { Category, Product } from '@/domain/types';
import { type Alert, buildAlerts } from '@/engine/alerts';
import { computeInsight, type ProductInsight } from '@/engine/inventory';
import {
  buildMLPayloadFromProduct,
  fetchAllBackendData,
  predictBatchWithML,
  predictWithMLDetailed,
  type MLPredictionResponse,
} from '@/services/apiClient';
import { type Action, reducer } from './reducer';
import { type AppState, createInitialState } from './state';

export interface StoreValue {
  state: AppState;
  dispatch: Dispatch<Action>;
  /** Predicciones por producto: alimentadas por el modelo ML en servidor (o respaldo controlado si degrada). */
  insights: Record<string, ProductInsight>;
  /** Mapa de últimas inferencias recibidas directamente desde el servidor Python (/api/predict). */
  mlPredictions: Record<string, MLPredictionResponse>;
  /** Estado del motor predictivo: 'ml' (Python PROY), 'degraded' (regla local de respaldo) o 'syncing'. */
  mlMode: 'ml' | 'degraded' | 'syncing';
  mlVersion: string | null;
  mlDegradedReason: string | null;
  /** Actualiza la inferencia ML de un SKU en vivo tras un movimiento o acción del usuario. */
  refreshMLForProduct: (productId: string, overrideStock?: number) => Promise<MLPredictionResponse | null>;
  /** Sincroniza los 33 SKUs contra el servicio de inferencia ML en servidor. */
  refreshAllMLPredictions: () => Promise<void>;
  /** Permite guardar manualmente una respuesta ML recién recibida en el estado global. */
  setProductMLPrediction: (pred: MLPredictionResponse) => void;
  alerts: Alert[];
  categories: Category[];
  categoryById: Record<string, Category>;
  productById: Record<string, Product>;
}

const StoreContext = createContext<StoreValue | null>(null);

/** Minutos de reloj virtual por segundo real a velocidad 1×. */
export const SIM_MINUTES_PER_SECOND = 5;

export function StoreProvider({ children, initialState }: { children: ReactNode; initialState?: AppState }) {
  const [state, dispatch] = useReducer(reducer, initialState, (init) => init ?? createInitialState());
  const [loading, setLoading] = useState(!initialState);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [retryCount, setRetryCount] = useState(0);

  const [mlPredictions, setMlPredictions] = useState<Record<string, MLPredictionResponse>>({});
  const [mlMode, setMlMode] = useState<'ml' | 'degraded' | 'syncing'>(initialState ? 'degraded' : 'syncing');
  const [mlVersion, setMlVersion] = useState<string | null>(null);
  const [mlDegradedReason, setMlDegradedReason] = useState<string | null>(null);

  const runBatchSync = useCallback(
    async (
      prods: Product[],
      hist: AppState['history'],
      nowTs: number,
      settings: AppState['settings'],
    ) => {
      if (!prods.length) return;
      setMlMode('syncing');
      const items = prods.map((p) => buildMLPayloadFromProduct(p, hist[p.id] ?? [], nowTs, settings));
      const batch = await predictBatchWithML(items);
      if (batch && batch.predictions.length > 0) {
        const nextMap: Record<string, MLPredictionResponse> = {};
        for (const pred of batch.predictions) {
          nextMap[pred.producto_id] = pred;
        }
        setMlPredictions(nextMap);
        setMlVersion(batch.model_version);
        if (batch.degraded) {
          setMlMode('degraded');
          setMlDegradedReason('Uno o más productos activaron degradación controlada en el servidor ML.');
        } else {
          setMlMode('ml');
          setMlDegradedReason(null);
        }
      } else {
        setMlMode('degraded');
        setMlDegradedReason('El servicio de inferencia ML no respondió; operando con regla estadística local de respaldo.');
      }
    },
    [],
  );

  // Carga e hidratación desde el Backend Flask + Supabase (con opción explícita de degradación controlada)
  useEffect(() => {
    if (initialState) return;
    let mounted = true;

    async function bootstrap() {
      setLoading(true);
      setLoadError(null);
      try {
        const data = await fetchAllBackendData();
        if (!mounted) return;
        if (data && data.products.length > 0) {
          dispatch({
            type: 'HYDRATE_FROM_BACKEND',
            products: data.products,
            movements: data.movements,
            history: data.history,
            orders: data.orders,
            todaySales: data.todaySales,
          });
          setLoading(false);
          // Hidratar predicciones reales desde el modelo Python exportado
          runBatchSync(data.products, data.history, Date.now(), state.settings);
        } else {
          setLoadError('El servidor backend respondió pero no se encontraron productos en Supabase.');
        }
      } catch (err: any) {
        if (!mounted) return;
        setLoadError(err?.message || 'No se pudo conectar con el backend en Render / Supabase.');
      }
    }

    bootstrap();
    return () => {
      mounted = false;
    };
  }, [retryCount, initialState]);

  const enterDegradedMode = useCallback(() => {
    setLoading(false);
    setMlMode('degraded');
    setMlDegradedReason('Modo degradado controlado activado manualmente por indisponibilidad temporal del servidor.');
  }, []);

  const { running, speed } = state.simulator;

  useEffect(() => {
    if (!running) return;
    const id = window.setInterval(() => dispatch({ type: 'TICK', minutes: SIM_MINUTES_PER_SECOND * speed }), 1000);
    return () => window.clearInterval(id);
  }, [running, speed]);

  const { products, history, todaySales, orders, now, settings, snoozed } = state;

  const setProductMLPrediction = useCallback((pred: MLPredictionResponse) => {
    setMlPredictions((prev) => ({ ...prev, [pred.producto_id]: pred }));
    setMlVersion(pred.model_version);
    if (pred.degraded) {
      setMlMode('degraded');
      setMlDegradedReason(pred.degradation_reason || 'Degradación controlada activa en servidor.');
    } else {
      setMlMode('ml');
      setMlDegradedReason(null);
    }
  }, []);

  const refreshMLForProduct = useCallback(
    async (productId: string, overrideStock?: number): Promise<MLPredictionResponse | null> => {
      const p = products.find((x) => x.id === productId);
      if (!p) return null;
      const payload = buildMLPayloadFromProduct(p, history[p.id] ?? [], now, settings, overrideStock);
      const res = await predictWithMLDetailed(payload);
      if (res.ok) {
        setProductMLPrediction(res.data);
        return res.data;
      }
      if (res.kind === 'degraded' && res.data) {
        setProductMLPrediction(res.data);
        return res.data;
      }
      setMlMode('degraded');
      setMlDegradedReason(res.message);
      return null;
    },
    [products, history, now, settings, setProductMLPrediction],
  );

  const refreshAllMLPredictions = useCallback(async () => {
    await runBatchSync(products, history, now, settings);
  }, [runBatchSync, products, history, now, settings]);

  // Recalcular insights combinando el modelo ML Python real con la proyección de fechas/calendario
  const insights = useMemo(() => {
    const pendingBy = new Map<string, typeof orders>();
    for (const o of orders) {
      if (o.status !== 'pendiente') continue;
      pendingBy.set(o.productId, [...(pendingBy.get(o.productId) ?? []), o]);
    }
    const out: Record<string, ProductInsight> = {};
    for (const p of products) {
      const base = computeInsight({
        product: p,
        history: history[p.id] ?? [],
        soldToday: todaySales[p.id] ?? 0,
        pendingOrders: pendingBy.get(p.id) ?? [],
        now,
        settings,
      });
      const ml = mlPredictions[p.id];
      if (ml) {
        const onHand = p.stockGondola + p.stockAlmacen;
        const mlDays = ml.demanda_predicha_dia > 0 ? onHand / ml.demanda_predicha_dia : base.daysToStockout;
        out[p.id] = {
          ...base,
          forecastDaily: ml.demanda_predicha_dia,
          safetyStock: ml.stock_seguridad_ss,
          reorderPoint: ml.punto_reorden_rop,
          daysToStockout: Number.isFinite(mlDays) ? Number(mlDays.toFixed(1)) : base.daysToStockout,
          stockoutProbability: ml.probabilidad_quiebre,
          risk: ml.riesgo,
          suggestedPacks: ml.pedido_sugerido_bultos,
          suggestedOrderQty: ml.pedido_sugerido_unidades,
          orderInDays: ml.requiere_orden ? 0 : base.orderInDays,
          quality: {
            ...base.quality,
            mape: ml.mape_modelo ?? base.quality.mape,
          },
        };
      } else {
        out[p.id] = base;
      }
    }
    return out;
  }, [products, history, todaySales, orders, now, settings, mlPredictions]);

  const alerts = useMemo(() => buildAlerts(products, insights, orders, now, snoozed), [products, insights, orders, now, snoozed]);

  const lookups = useMemo(
    () => ({
      categories: CATEGORIES,
      categoryById: Object.fromEntries(CATEGORIES.map((c) => [c.id, c])),
    }),
    [],
  );
  const productById = useMemo(() => Object.fromEntries(products.map((p) => [p.id, p])), [products]);

  const value = useMemo<StoreValue>(
    () => ({
      state,
      dispatch,
      insights,
      mlPredictions,
      mlMode,
      mlVersion,
      mlDegradedReason,
      refreshMLForProduct,
      refreshAllMLPredictions,
      setProductMLPrediction,
      alerts,
      productById,
      ...lookups,
    }),
    [
      state,
      insights,
      mlPredictions,
      mlMode,
      mlVersion,
      mlDegradedReason,
      refreshMLForProduct,
      refreshAllMLPredictions,
      setProductMLPrediction,
      alerts,
      productById,
      lookups,
    ],
  );

  if (loading) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center bg-[#0B1528] px-4 text-white">
        <div className="relative flex w-full max-w-md flex-col items-center text-center">
          <div className="mb-5 flex h-16 w-16 items-center justify-center rounded-2xl bg-gradient-to-tr from-[#D6001C] to-[#E53935] shadow-xl shadow-red-600/30">
            <span className="text-2xl font-black tracking-tighter text-white">3A</span>
          </div>

          <h1 className="text-xl font-bold tracking-tight text-white mb-1.5">
            Sistema de Inventario Inteligente
          </h1>
          <p className="text-xs text-slate-400 mb-6">
            Tiendas 3A — Sede Av. Tantamayo 1032, SMP · Modelo Predictivo PROY
          </p>

          <div className="w-full rounded-2xl border border-slate-800 bg-slate-900/80 p-5 shadow-2xl backdrop-blur-md mb-4 text-left">
            <div className="flex items-start gap-3">
              <Loader2 className="mt-0.5 h-5 w-5 animate-spin text-[#D6001C] shrink-0" />
              <div>
                <p className="text-xs font-semibold text-slate-200">
                  Conectando con Backend ML (Render) y Supabase...
                </p>
                <p className="mt-1 text-[11px] leading-relaxed text-slate-400">
                  Cargando catálogo oficial de 33 productos, kardex, órdenes e inferencias del modelo PROY desde la nube.
                </p>
                <p className="mt-2 text-[10px] text-slate-500 italic">
                  * Si el backend gratuito en Render está en reposo (cold start), puede tardar entre 20 y 35 segundos.
                </p>
              </div>
            </div>
          </div>

          {loadError && (
            <div className="w-full rounded-2xl border border-rose-500/30 bg-rose-950/40 p-4 text-left mb-4 space-y-2.5">
              <div className="flex items-center gap-2 text-rose-300 text-xs font-bold">
                <AlertTriangle size={15} />
                <span>Error de conexión con el Backend</span>
              </div>
              <p className="text-[11px] text-rose-200/80 leading-relaxed">
                {loadError}
              </p>
              <button
                type="button"
                onClick={() => setRetryCount((c) => c + 1)}
                className="flex w-full items-center justify-center gap-2 rounded-xl bg-[#D6001C] py-2.5 text-xs font-bold text-white shadow-md shadow-red-600/20 hover:bg-[#b00017] transition-all"
              >
                <RefreshCw size={13} />
                Reintentar conexión
              </button>
              <button
                type="button"
                onClick={enterDegradedMode}
                className="flex w-full items-center justify-center gap-2 rounded-xl border border-amber-400/40 bg-amber-500/15 py-2 text-xs font-semibold text-amber-200 hover:bg-amber-500/25 transition-all"
              >
                <ShieldAlert size={13} />
                Continuar en Modo Degradado (regla local de respaldo)
              </button>
            </div>
          )}
        </div>
      </div>
    );
  }

  return <StoreContext.Provider value={value}>{children}</StoreContext.Provider>;
}

export function useStore(): StoreValue {
  const ctx = useContext(StoreContext);
  if (!ctx) throw new Error('useStore debe usarse dentro de <StoreProvider>');
  return ctx;
}
