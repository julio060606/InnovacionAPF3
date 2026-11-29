import { BrainCircuit, CalendarClock, ChevronDown, Download, Hourglass, Layers, PackageCheck, PackageSearch, RefreshCw, ShieldAlert, Truck, X } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { MLInferenceButton } from '@/components/inventory/MLInferenceDialog';
import { useActions } from '@/components/inventory/ActionsProvider';
import { FilterBar } from '@/components/inventory/FilterBar';
import { dayWord, orderWhen, packText, stockoutSpan, stockoutWhen } from '@/components/inventory/labels';
import { PageHeader } from '@/components/layout/AppShell';
import { AiTag, RiskBadge } from '@/components/ui/Badges';
import { EmptyState } from '@/components/ui/EmptyState';
import { Kpi, KpiStrip } from '@/components/ui/Kpi';
import { Panel } from '@/components/ui/Panel';
import { ProductAvatar } from '@/components/ui/ProductAvatar';
import { Segmented } from '@/components/ui/Segmented';
import { useToast } from '@/components/ui/Toast';
import type { EngineSettings, Product } from '@/domain/types';
import type { ProductInsight } from '@/engine/inventory';
import { RISK_COLOR, RISK_LABEL } from '@/lib/colors';
import { downloadCsv } from '@/lib/csv';
import { formatDayShort, toDateKey } from '@/lib/dates';
import { money, number, probability, qty, signedPercent } from '@/lib/format';
import {
  fetchClustersFromBackend,
  updateOrderStatusInBackend,
  type ClusteringResponse,
} from '@/services/apiClient';
import { useFilteredProducts } from '@/store/hooks';
import { useStore } from '@/store/StoreProvider';

const RISK_RANK = { critico: 0, alto: 1, medio: 2, bajo: 3 } as const;

export default function PredictionsPage() {
  const {
    state,
    insights,
    mlMode,
    mlVersion,
    mlDegradedReason,
    refreshAllMLPredictions,
    dispatch,
    categoryById,
    productById,
  } = useStore();
  const { openOrder } = useActions();
  const toast = useToast();
  const filtered = useFilteredProducts();
  const today = toDateKey(new Date(state.now));
  const [showMethod, setShowMethod] = useState(false);
  const [showClusters, setShowClusters] = useState(false);
  const [clusters, setClusters] = useState<ClusteringResponse | null>(null);

  useEffect(() => {
    fetchClustersFromBackend().then((c) => {
      if (c) setClusters(c);
    });
  }, []);

  const rows = useMemo(
    () =>
      [...filtered].sort(
        (a, b) =>
          RISK_RANK[insights[a.id].risk] - RISK_RANK[insights[b.id].risk] || insights[a.id].daysToStockout - insights[b.id].daysToStockout,
      ),
    [filtered, insights],
  );
  const toOrder = state.products.filter((p) => insights[p.id].orderInDays === 0 && insights[p.id].suggestedOrderQty > 0);
  const soon = state.products.filter((p) => insights[p.id].daysToStockout <= 3).length;
  const avgProb = state.products.reduce((s, p) => s + insights[p.id].stockoutProbability, 0) / Math.max(state.products.length, 1);
  const orderCost = toOrder.reduce((s, p) => s + insights[p.id].suggestedOrderQty * p.cost, 0);
  const pending = state.orders.filter((o) => o.status === 'pendiente');

  const setSettings = (patch: Partial<EngineSettings>) => dispatch({ type: 'SET_SETTINGS', patch });

  const exportCsv = () =>
    downloadCsv(
      `predicciones-3a-${today}.csv`,
      rows.map((p) => {
        const i = insights[p.id];
        return {
          SKU: p.sku,
          Producto: p.name,
          'Consumo promedio 7d': number(i.avgDaily7),
          'Pronóstico diario': number(i.forecastDaily),
          'Tendencia semanal': signedPercent(i.trendWeekly),
          'Stock total': i.onHand,
          'En camino': i.onOrder,
          'Días para agotarse': Number.isFinite(i.daysToStockout) ? number(i.daysToStockout) : '>60',
          'Fecha de agotamiento': i.stockoutDate ?? '',
          'Fecha sugerida de pedido': i.orderDate ?? '',
          'Reabastecimiento estimado': i.restockDate ?? '',
          'Stock de seguridad': number(i.safetyStock),
          'Punto de reorden': number(i.reorderPoint),
          'Pedido sugerido': i.suggestedOrderQty,
          'Prob. de quiebre': probability(i.stockoutProbability),
          Riesgo: RISK_LABEL[i.risk],
          'MAPE modelo (%)': number(i.quality.mape),
          'Versión modelo': mlVersion ?? 'respaldo-local',
        };
      }),
    );

  return (
    <>
      <PageHeader
        title="Módulo predictivo"
        description="Predicción de demanda con modelo ML PROY desplegado en servidor, cálculo de punto de reorden (ROP), pedido sugerido y riesgo de desabastecimiento."
        actions={
          <>
            <MLInferenceButton />
            <button className="btn-outline" onClick={exportCsv}>
              <Download size={16} aria-hidden /> CSV
            </button>
            <button className="btn-brand" disabled={toOrder.length === 0} onClick={() => openOrder(toOrder.map((p) => ({ productId: p.id, qty: insights[p.id].suggestedOrderQty })))}>
              <Truck size={16} aria-hidden /> Generar {toOrder.length} pedidos sugeridos
            </button>
          </>
        }
      />

      {/* Banner de trazabilidad del motor ML o Modo Degradado Controlado (Paso 3) */}
      <div
        className={`mb-4 flex flex-wrap items-center justify-between gap-2 rounded-xl border px-4 py-2.5 text-xs ${
          mlMode === 'ml'
            ? 'border-emerald-200 bg-emerald-50/70 text-emerald-950'
            : mlMode === 'degraded'
            ? 'border-amber-300 bg-amber-50 text-amber-950'
            : 'border-sky-200 bg-sky-50 text-sky-950'
        }`}
      >
        <div className="flex items-center gap-2">
          {mlMode === 'degraded' ? <ShieldAlert size={16} className="text-amber-700 shrink-0" /> : <BrainCircuit size={16} className="text-emerald-700 shrink-0" />}
          <span>
            {mlMode === 'ml' ? (
              <>
                <strong>Modelo ML PROY activo en servidor:</strong> versión <code className="font-mono font-bold">{mlVersion}</code> · Predicciones de los {state.products.length} SKUs calculadas en Python y auditables en Supabase.
              </>
            ) : mlMode === 'degraded' ? (
              <>
                <strong>Degradación controlada activa:</strong> {mlDegradedReason || 'El servicio de inferencia ML no respondió. Operando con regla manual/local de respaldo.'}
              </>
            ) : (
              <>Sincronizando predicciones de los {state.products.length} SKUs con el servidor ML PROY...</>
            )}
          </span>
        </div>
        <button type="button" onClick={refreshAllMLPredictions} className="btn-outline h-7 bg-white text-[11px]">
          <RefreshCw size={12} /> Resincronizar ML
        </button>
      </div>

      <KpiStrip className="grid-cols-2 lg:grid-cols-4">
        <Kpi label="Pedidos sugeridos para hoy" value={toOrder.length} sub={`Costo estimado ${money(orderCost)}`} icon={Truck} tone={toOrder.length ? 'medio' : 'default'} />
        <Kpi label="Se agotan en ≤ 3 días" value={soon} sub="Considera pedidos en camino" icon={Hourglass} tone={soon ? 'critico' : 'bajo'} />
        <Kpi label="Prob. media de quiebre" value={probability(avgProb)} sub="Antes de la próxima reposición" icon={BrainCircuit} tone={avgProb > 0.2 ? 'alto' : 'bajo'} />
        <Kpi label="Pedidos en camino" value={pending.length} sub="Persistidos en Supabase" icon={CalendarClock} />
      </KpiStrip>

      <Panel
        className="mt-4"
        title="Parámetros del motor y umbral de decisión"
        subtitle="Ajusta el nivel de servicio (umbral) y las reglas de cobertura en tiempo real"
        actions={
          <button className="inline-flex items-center gap-1 text-xs font-semibold text-ink hover:underline" onClick={() => setShowMethod((v) => !v)} aria-expanded={showMethod}>
            ¿Cómo se calcula? <ChevronDown size={14} className={`transition-transform ${showMethod ? 'rotate-180' : ''}`} aria-hidden />
          </button>
        }
      >
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <Field label="Nivel de servicio" hint="Define el stock de seguridad (z)">
            <Segmented<number>
              value={state.settings.serviceLevel}
              onChange={(v) => setSettings({ serviceLevel: v as EngineSettings['serviceLevel'] })}
              options={[
                { value: 0.9, label: '90 %' },
                { value: 0.95, label: '95 %' },
                { value: 0.99, label: '99 %' },
              ]}
            />
          </Field>
          <Field label={`Cobertura del pedido: ${state.settings.coverageDays} días`} hint="Días que debe durar el pedido tras llegar">
            <input type="range" min={3} max={21} value={state.settings.coverageDays} onChange={(e) => setSettings({ coverageDays: Number(e.target.value) })} className="w-full accent-ink" aria-label="Días de cobertura" />
          </Field>
          <Field label="Historia para entrenar" hint="Ventana de ventas analizada">
            <Segmented<number>
              value={state.settings.lookbackDays}
              onChange={(v) => setSettings({ lookbackDays: v })}
              options={[
                { value: 28, label: '28 d' },
                { value: 42, label: '42 d' },
                { value: 56, label: '56 d' },
              ]}
            />
          </Field>
          <Field label="Horizonte de los gráficos" hint="Días de pronóstico mostrados">
            <Segmented<number>
              value={state.settings.horizonDays}
              onChange={(v) => setSettings({ horizonDays: v })}
              options={[
                { value: 7, label: '7 d' },
                { value: 14, label: '14 d' },
                { value: 28, label: '28 d' },
              ]}
            />
          </Field>
        </div>
        {showMethod && <Methodology />}
      </Panel>

      {/* Extensión opcional Sesión 16: Clustering K-Means */}
      {clusters && (
        <Panel
          className="mt-4"
          title={`Segmentación de SKUs (Clustering ${clusters.algoritmo}, k=${clusters.k_seleccionado})`}
          subtitle={`Extensión Sesión 16 · Silhouette = ${clusters.silhouette_score} · Davies-Bouldin = ${clusters.davies_bouldin_index}`}
          actions={
            <button
              className="inline-flex items-center gap-1 text-xs font-semibold text-ink hover:underline"
              onClick={() => setShowClusters((v) => !v)}
              aria-expanded={showClusters}
            >
              <Layers size={14} /> {showClusters ? 'Ocultar segmentos' : 'Ver acciones por clúster'}
              <ChevronDown size={14} className={`transition-transform ${showClusters ? 'rotate-180' : ''}`} />
            </button>
          }
        >
          {showClusters ? (
            <div className="grid gap-3 md:grid-cols-3">
              {clusters.clusters.map((c) => (
                <div key={c.cluster_id} className="rounded-xl border border-line bg-page/60 p-3.5 text-xs space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span className="font-bold text-ink">C{c.cluster_id}: {c.nombre}</span>
                    <span className="rounded-full bg-ink px-2 py-0.5 text-[10px] font-bold text-white">{c.cantidad_skus} SKUs</span>
                  </div>
                  <div className="text-[11px] text-muted">
                    Demanda prom.: <strong className="text-ink">{c.demanda_media_prom}</strong> un/día · Precio prom.: <strong className="text-ink">S/ {c.precio_prom}</strong> · FDS: <strong className="text-ink">{c.ratio_fds_prom}×</strong>
                  </div>
                  <p className="rounded-lg bg-white p-2 text-[11px] leading-relaxed text-ink border border-line/70">
                    <strong>Acción de negocio:</strong> {c.accion_negocio}
                  </p>
                  <div className="text-[10px] text-muted">
                    Ejemplos: {c.skus_ejemplo.join(', ')}
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-xs text-muted">{clusters.trazabilidad_apf1}</p>
          )}
        </Panel>
      )}

      <div className="mt-6">
        <FilterBar count={filtered.length} total={state.products.length} />
      </div>

      {rows.length === 0 ? (
        <div className="panel">
          <EmptyState icon={PackageSearch} title="Ningún producto coincide con los filtros" />
        </div>
      ) : (
        <>
          <div className="panel hidden overflow-hidden lg:block">
            <div className="scroll-thin overflow-x-auto">
              <table className="w-full min-w-[1100px]">
                <thead className="border-b border-line bg-page/60">
                  <tr>
                    <th className="th pl-5">Producto</th>
                    <th className="th text-right">Consumo prom./día</th>
                    <th className="th text-right">Stock total</th>
                    <th className="th">Tiempo para agotarse</th>
                    <th className="th">Pedir</th>
                    <th className="th">Reabastecimiento</th>
                    <th className="th">Pedido sugerido</th>
                    <th className="th w-[150px]">Prob. de quiebre</th>
                    <th className="th pr-5">Riesgo</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {rows.map((p) => (
                    <PredictionRow key={p.id} p={p} i={insights[p.id]} today={today} />
                  ))}
                </tbody>
              </table>
            </div>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:hidden">
            {rows.map((p) => (
              <PredictionCard key={p.id} p={p} i={insights[p.id]} today={today} />
            ))}
          </div>
        </>
      )}

      <Panel className="mt-4" title="Pedidos en camino" subtitle="Llegan al almacén al abrir la tienda en la fecha estimada (persistidos en Supabase)" bodyClassName="p-0">
        {pending.length === 0 ? (
          <p className="px-5 py-6 text-sm text-muted">No hay pedidos pendientes.</p>
        ) : (
          <ul className="divide-y divide-line">
            {pending.map((o) => {
              const p = productById[o.productId];
              if (!p) return null;
              return (
                <li key={o.id} className="flex flex-wrap items-center gap-3 px-4 py-3 sm:px-5">
                  <ProductAvatar product={p} category={categoryById[p.categoryId]} size={32} />
                  <div className="min-w-0 flex-1">
                    <div className="truncate text-sm font-semibold">{p.name}</div>
                    <div className="text-xs text-muted">
                      {o.id} · {qty(o.qty, p.unit)} · llega <strong className="text-ink">{dayWord(o.etaDate, today)}</strong> ({formatDayShort(o.etaDate)})
                    </div>
                  </div>
                  <button
                    className="btn-outline h-8 text-xs"
                    onClick={async () => {
                      dispatch({ type: 'RECEIVE_ORDER', orderId: o.id });
                      const ok = await updateOrderStatusInBackend(o.id, 'recibido');
                      toast(
                        ok
                          ? `Pedido ${o.id} de ${p.name} recibido en almacén y actualizado en Supabase.`
                          : `Pedido ${o.id} recibido localmente (sin respuesta de Supabase).`,
                        ok ? 'success' : 'warning',
                      );
                    }}
                  >
                    <PackageCheck size={14} aria-hidden /> Recibir
                  </button>
                  <button
                    className="btn-ghost h-8 text-xs text-muted"
                    onClick={async () => {
                      dispatch({ type: 'CANCEL_ORDER', orderId: o.id });
                      await updateOrderStatusInBackend(o.id, 'cancelado');
                      toast(`Pedido ${o.id} cancelado en Supabase.`, 'info');
                    }}
                  >
                    <X size={14} aria-hidden /> Cancelar
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </Panel>
    </>
  );
}

function Field({ label, hint, children }: { label: string; hint: string; children: React.ReactNode }) {
  return (
    <div>
      <div className="text-xs font-semibold text-ink">{label}</div>
      <div className="mb-2 text-[11px] text-muted">{hint}</div>
      {children}
    </div>
  );
}

function ProbBar({ p, risk }: { p: number; risk: ProductInsight['risk'] }) {
  return (
    <div className="flex items-center gap-2">
      <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-line">
        <div className="h-full rounded-full" style={{ width: `${Math.max(2, p * 100)}%`, background: RISK_COLOR[risk] }} />
      </div>
      <span className="num w-10 text-right text-xs font-semibold">{probability(p)}</span>
    </div>
  );
}

function OrderButton({ p, i }: { p: Product; i: ProductInsight }) {
  const { openOrder } = useActions();
  if (i.suggestedOrderQty <= 0) return <span className="text-xs text-muted">—</span>;
  const now = i.orderInDays === 0;
  return (
    <button
      onClick={() => openOrder([{ productId: p.id, qty: i.suggestedOrderQty }])}
      className={`group text-left ${now ? '' : 'opacity-80'}`}
      title="Generar pedido"
    >
      <div className={`num text-sm font-bold ${now ? 'text-ink group-hover:underline' : 'text-muted'}`}>{packText(p, i.suggestedPacks)}</div>
      <div className="num text-[11px] text-muted">
        {qty(i.suggestedOrderQty, p.unit)} · {money(i.suggestedOrderQty * p.cost)}
      </div>
    </button>
  );
}

function PredictionRow({ p, i, today }: { p: Product; i: ProductInsight; today: string }) {
  const { categoryById } = useStore();
  return (
    <tr className="hover:bg-page/50">
      <td className="td pl-5">
        <div className="flex items-center gap-3">
          <ProductAvatar product={p} category={categoryById[p.categoryId]} />
          <div className="min-w-0 max-w-[230px]">
            <Link to={`/analisis?p=${p.id}`} className="block truncate font-semibold hover:underline">
              {p.name}
            </Link>
            <div className="text-xs text-muted">
              Entrega {p.leadTimeDays} d · {p.packLabel}
            </div>
          </div>
        </div>
      </td>
      <td className="td num text-right">
        <div className="font-semibold">{qty(i.avgDaily7, p.unit)}</div>
        <div className={`whitespace-nowrap text-[11px] ${i.trendWeekly > 0.02 ? 'text-riskText-alto' : i.trendWeekly < -0.02 ? 'text-riskText-bajo' : 'text-muted'}`}>
          {signedPercent(i.trendWeekly)}/sem · pron. {number(i.forecastDaily)}
        </div>
      </td>
      <td className="td num text-right">
        <div className="font-semibold">{qty(i.onHand, p.unit)}</div>
        {i.onOrder > 0 && <div className="text-[11px] text-riskText-bajo">+{number(i.onOrder)} en camino</div>}
      </td>
      <td className="td">
        <div className="num font-semibold">{stockoutSpan(i)}</div>
        <div className="num text-[11px] text-muted">{stockoutWhen(i, today)}</div>
      </td>
      <td className="td">
        <span className={`num whitespace-nowrap text-sm font-semibold ${i.orderInDays === 0 ? 'text-brand-dark' : ''}`}>{orderWhen(i, today)}</span>
      </td>
      <td className="td">
        {i.restockDate ? (
          <>
            <div className="num text-sm font-semibold">{dayWord(i.restockDate, today)}</div>
            <div className="text-[11px] text-muted">{i.restockSource === 'pedido' ? 'Pedido en camino' : 'Si se pide a tiempo'}</div>
          </>
        ) : (
          <span className="text-xs text-muted">—</span>
        )}
        {i.gapBeforeRestock && i.onHand > 0 && <div className="text-[11px] font-semibold text-riskText-critico">Quiebre antes de llegar</div>}
      </td>
      <td className="td">
        <OrderButton p={p} i={i} />
      </td>
      <td className="td">
        <ProbBar p={i.stockoutProbability} risk={i.risk} />
      </td>
      <td className="td pr-5">
        <RiskBadge risk={i.risk} />
      </td>
    </tr>
  );
}

function PredictionCard({ p, i, today }: { p: Product; i: ProductInsight; today: string }) {
  const { categoryById } = useStore();
  const { openOrder } = useActions();
  return (
    <article className="panel min-w-0 p-4">
      <div className="flex items-start gap-3">
        <ProductAvatar product={p} category={categoryById[p.categoryId]} size={40} />
        <div className="min-w-0 flex-1">
          <Link to={`/analisis?p=${p.id}`} className="block truncate font-semibold">
            {p.name}
          </Link>
          <div className="text-xs text-muted">
            {qty(i.avgDaily7, p.unit)}/día · {signedPercent(i.trendWeekly)}/sem
          </div>
        </div>
        <RiskBadge risk={i.risk} size="xs" />
      </div>
      <dl className="mt-3 grid grid-cols-2 gap-x-3 gap-y-2 text-xs">
        <Stat label="Se agota en" value={stockoutSpan(i)} sub={stockoutWhen(i, today)} />
        <Stat label="Reabastecimiento" value={i.restockDate ? dayWord(i.restockDate, today) : '—'} sub={i.restockSource === 'pedido' ? 'Pedido en camino' : orderWhen(i, today)} />
        <Stat label="Stock total" value={qty(i.onHand, p.unit)} sub={i.onOrder ? `+${number(i.onOrder)} en camino` : undefined} />
        <Stat label="Prob. de quiebre" value={probability(i.stockoutProbability)} />
      </dl>
      {i.suggestedOrderQty > 0 && (
        <button className={`mt-3 w-full ${i.orderInDays === 0 ? 'btn-primary' : 'btn-outline'}`} onClick={() => openOrder([{ productId: p.id, qty: i.suggestedOrderQty }])}>
          <Truck size={15} aria-hidden /> {i.orderInDays === 0 ? 'Pedir' : 'Próximo pedido:'} {packText(p, i.suggestedPacks)} ({qty(i.suggestedOrderQty, p.unit)})
        </button>
      )}
    </article>
  );
}

function Stat({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="rounded-lg bg-page px-2.5 py-2">
      <dt className="text-[11px] font-semibold text-muted">{label}</dt>
      <dd className="num text-sm font-bold text-ink">{value}</dd>
      {sub && <dd className="num text-[11px] text-muted">{sub}</dd>}
    </div>
  );
}

function Methodology() {
  const items = [
    ['Modelo ML PROY en servidor', 'Pipeline supervisado en scikit-learn (ExtraTreesRegressor / GradientBoosting seleccionado por CV MAPE en train) con variables de rezago, estacionalidad cíclica, feriados nacionales y margen comercial.'],
    ['Degradación controlada', 'Si el servicio ML no responde o recibe datos fuera de rango, el sistema conmuta automáticamente a la regla manual de respaldo (60% Lag-7d + 40% Media 7d) y alerta al Jefe de Tienda.'],
    ['Stock de seguridad (SS)', 'SS = z × σ × √(tiempo de entrega), donde z corresponde al nivel de servicio configurable (90%, 95% o 99%).'],
    ['Punto de reorden (ROP)', 'ROP = demanda predicha × (tiempo de entrega + 1 día de revisión) + SS. Si el stock cae por debajo, se emite recomendación de compra a bulto cerrado.'],
    ['Trazabilidad auditable', 'Cada predicción individual se registra en Supabase (predicciones_ml) con entrada JSONB, demanda diaria, probabilidad, versión con hash SHA-256 y fecha/hora.'],
    ['Supervisión humana (Ley N.° 31814)', 'El modelo recomienda cantidades y prioriza alertas, pero toda orden de compra requiere confirmación explícita del personal de tienda.'],
  ];
  return (
    <div className="mt-5 grid gap-3 border-t border-line pt-4 md:grid-cols-2">
      {items.map(([t, d]) => (
        <div key={t} className="rounded-lg bg-page p-3">
          <div className="mb-1 flex items-center gap-2 text-sm font-semibold text-ink">
            <AiTag /> {t}
          </div>
          <p className="text-xs leading-relaxed text-muted">{d}</p>
        </div>
      ))}
    </div>
  );
}
