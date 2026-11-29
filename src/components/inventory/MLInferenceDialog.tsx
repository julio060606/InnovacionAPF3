import { useEffect, useState } from 'react';
import {
  AlertTriangle,
  BrainCircuit,
  CheckCircle2,
  Database,
  Loader2,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  Truck,
  XCircle,
} from 'lucide-react';
import { useActions } from '@/components/inventory/ActionsProvider';
import { Modal } from '@/components/ui/Modal';
import { useToast } from '@/components/ui/Toast';
import { money, probability } from '@/lib/format';
import {
  buildMLPayloadFromProduct,
  fetchPredictionLogs,
  predictWithMLDetailed,
  type MLPredictionRequest,
  type MLPredictionResponse,
  type PredictionLogRecord,
} from '@/services/apiClient';
import { useStore } from '@/store/StoreProvider';

export function MLInferenceButton() {
  const { state, productById, setProductMLPrediction } = useStore();
  const { openOrder } = useActions();
  const toast = useToast();

  const [modalOpen, setModalOpen] = useState(false);
  const [activeTab, setActiveTab] = useState<'live' | 'logs'>('live');
  const [loading, setLoading] = useState(false);
  const [isWaking, setIsWaking] = useState(false);

  const [selectedProdId, setSelectedProdId] = useState<string>('fv-mandarina');
  const [stockInput, setStockInput] = useState<string>('16');
  const [precioInput, setPrecioInput] = useState<string>('4.5');
  const [costoInput, setCostoInput] = useState<string>('3.1');
  const [lag1Input, setLag1Input] = useState<string>('18');
  const [lag7Input, setLag7Input] = useState<string>('22');
  const [serviceLevel, setServiceLevel] = useState<number>(0.95);

  const [result, setResult] = useState<MLPredictionResponse | null>(null);
  const [validationError, setValidationError] = useState<{ message: string; details: string[] } | null>(null);
  const [networkError, setNetworkError] = useState<string | null>(null);

  const [logs, setLogs] = useState<PredictionLogRecord[]>([]);
  const [logsLoading, setLogsLoading] = useState(false);

  const syncFormWithProduct = (prodId: string) => {
    const p = state.products.find((prod) => prod.id === prodId) || state.products[0];
    if (!p) return;
    const basePayload = buildMLPayloadFromProduct(p, state.history[p.id] ?? [], state.now, state.settings);
    setSelectedProdId(p.id);
    setStockInput(String(basePayload.stock_actual));
    setPrecioInput(String(basePayload.precio));
    setCostoInput(String(basePayload.costo));
    setLag1Input(String(basePayload.lag_1d));
    setLag7Input(String(basePayload.lag_7d));
    setServiceLevel(state.settings.serviceLevel);
  };

  useEffect(() => {
    if (modalOpen && activeTab === 'logs') {
      loadLogs();
    }
  }, [modalOpen, activeTab]);

  const loadLogs = async () => {
    setLogsLoading(true);
    const data = await fetchPredictionLogs(20);
    setLogs(data ?? []);
    setLogsLoading(false);
  };

  const executeCall = async (payload: MLPredictionRequest, label: string) => {
    setLoading(true);
    setIsWaking(false);
    setValidationError(null);
    setNetworkError(null);

    const res = await predictWithMLDetailed(payload, (waking) => setIsWaking(waking));
    setLoading(false);
    setIsWaking(false);

    if (res.ok) {
      setResult(res.data);
      setProductMLPrediction(res.data);
      toast(
        res.data.degraded
          ? `Degradación controlada activada (${label}).`
          : `Inferencia ML PROY completada para ${res.data.sku} (${res.data.model_version}).`,
        res.data.degraded ? 'warning' : 'info',
      );
      return;
    }

    if (res.kind === 'validation') {
      setResult(null);
      setValidationError({ message: res.message, details: res.details });
      toast('Entrada inválida rechazada correctamente por el servidor (HTTP 400).', 'warning');
      return;
    }

    if (res.kind === 'degraded' && res.data) {
      setResult(res.data);
      toast('Servicio de inferencia no disponible: modo degradado controlado activo.', 'warning');
      return;
    }

    setResult(null);
    setNetworkError(res.message);
    toast('No se pudo contactar al backend; aplicando degradación controlada local.', 'warning');
  };

  const openAndRunNormal = async () => {
    syncFormWithProduct(selectedProdId);
    setModalOpen(true);
    setActiveTab('live');
    const p = state.products.find((prod) => prod.id === selectedProdId) || state.products[0];
    if (!p) return;
    const payload = buildMLPayloadFromProduct(p, state.history[p.id] ?? [], state.now, state.settings);
    await executeCall(payload, p.name);
  };

  const runFromForm = async (override?: Partial<MLPredictionRequest>, label = 'Formulario actual') => {
    const p = state.products.find((prod) => prod.id === selectedProdId) || state.products[0];
    if (!p) return;
    const base = buildMLPayloadFromProduct(p, state.history[p.id] ?? [], state.now, state.settings);
    const payload: MLPredictionRequest = {
      ...base,
      stock_actual: Number(stockInput),
      precio: Number(precioInput),
      costo: Number(costoInput),
      lag_1d: Number(lag1Input),
      lag_7d: Number(lag7Input),
      nivel_servicio: serviceLevel,
      ...override,
    };
    await executeCall(payload, label);
  };

  const currentProd = productById[selectedProdId] || state.products[0];
  const unitLabel = currentProd?.unit || 'un';

  return (
    <>
      <button
        onClick={openAndRunNormal}
        disabled={loading}
        className="btn-outline flex items-center gap-1.5 border-emerald-600/30 text-emerald-800 hover:bg-emerald-50"
        title="Ejecutar inferencia real con el modelo PROY (.joblib), probar validaciones y ver historial en BD"
      >
        {loading ? <Loader2 size={16} className="animate-spin text-emerald-600" /> : <BrainCircuit size={16} className="text-emerald-700" />}
        <span>{loading ? (isWaking ? 'Despertando Render (~30s)...' : 'Consultando API...') : 'Consola ML PROY en vivo'}</span>
      </button>

      {modalOpen && (
        <Modal
          open={modalOpen}
          onClose={() => setModalOpen(false)}
          title="Consola de Inferencia ML en Vivo (PROY)"
          subtitle="Modelo exportado en servidor Python (.joblib) · Validaciones, degradación controlada y log auditable en Supabase"
          width="sm:max-w-2xl"
        >
          <div className="space-y-4">
            {/* Selector de pestañas */}
            <div className="flex gap-2 border-b border-line pb-2">
              <button
                type="button"
                onClick={() => setActiveTab('live')}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
                  activeTab === 'live' ? 'bg-ink text-white' : 'bg-page text-muted hover:text-ink'
                }`}
              >
                <span className="inline-flex items-center gap-1.5">
                  <Sparkles size={13} /> Inferencia y pruebas en vivo
                </span>
              </button>
              <button
                type="button"
                onClick={() => setActiveTab('logs')}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
                  activeTab === 'logs' ? 'bg-ink text-white' : 'bg-page text-muted hover:text-ink'
                }`}
              >
                <span className="inline-flex items-center gap-1.5">
                  <Database size={13} /> Registro auditable en BD ({logs.length})
                </span>
              </button>
            </div>

            {activeTab === 'live' ? (
              <>
                {/* Selector de SKU y parámetros editables */}
                <div className="space-y-3 rounded-xl border border-line bg-page/50 p-3.5">
                  <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
                    <div className="flex-1">
                      <label htmlFor="ml-product-select" className="mb-1 block text-[11px] font-semibold uppercase tracking-wider text-muted">
                        Producto (33 SKUs reales del catálogo)
                      </label>
                      <select
                        id="ml-product-select"
                        value={selectedProdId}
                        onChange={(e) => syncFormWithProduct(e.target.value)}
                        disabled={loading}
                        className="input h-9 w-full text-xs font-medium"
                      >
                        {state.products.map((p) => (
                          <option key={p.id} value={p.id}>
                            {p.sku} — {p.name} (Stock: {p.stockGondola + p.stockAlmacen} {p.unit})
                          </option>
                        ))}
                      </select>
                    </div>
                    <button
                      type="button"
                      onClick={() => runFromForm(undefined, currentProd?.name || 'SKU')}
                      disabled={loading}
                      className="btn-primary h-9 shrink-0 text-xs"
                    >
                      {loading ? <Loader2 size={14} className="animate-spin" /> : <RefreshCw size={14} />}
                      Predecir con ML
                    </button>
                  </div>

                  <div className="grid grid-cols-2 gap-2 sm:grid-cols-6 text-xs">
                    <label className="block">
                      <span className="text-[10px] font-semibold text-muted">Stock actual</span>
                      <input type="number" step="0.5" value={stockInput} onChange={(e) => setStockInput(e.target.value)} className="input num mt-0.5 h-8 text-xs" />
                    </label>
                    <label className="block">
                      <span className="text-[10px] font-semibold text-muted">Precio (S/)</span>
                      <input type="number" step="0.1" value={precioInput} onChange={(e) => setPrecioInput(e.target.value)} className="input num mt-0.5 h-8 text-xs" />
                    </label>
                    <label className="block">
                      <span className="text-[10px] font-semibold text-muted">Costo (S/)</span>
                      <input type="number" step="0.1" value={costoInput} onChange={(e) => setCostoInput(e.target.value)} className="input num mt-0.5 h-8 text-xs" />
                    </label>
                    <label className="block">
                      <span className="text-[10px] font-semibold text-muted">Venta ayer</span>
                      <input type="number" step="0.5" value={lag1Input} onChange={(e) => setLag1Input(e.target.value)} className="input num mt-0.5 h-8 text-xs" />
                    </label>
                    <label className="block">
                      <span className="text-[10px] font-semibold text-muted">Venta hace 7d</span>
                      <input type="number" step="0.5" value={lag7Input} onChange={(e) => setLag7Input(e.target.value)} className="input num mt-0.5 h-8 text-xs" />
                    </label>
                    <label className="block">
                      <span className="text-[10px] font-semibold text-muted">Umbral (NS)</span>
                      <select value={serviceLevel} onChange={(e) => setServiceLevel(Number(e.target.value))} className="input mt-0.5 h-8 text-xs">
                        <option value={0.9}>90%</option>
                        <option value={0.95}>95%</option>
                        <option value={0.99}>99%</option>
                      </select>
                    </label>
                  </div>

                  {/* Escenarios de prueba exigidos por Paso 3 (Demo en vivo) */}
                  <div className="flex flex-wrap items-center gap-2 border-t border-line pt-2.5">
                    <span className="text-[11px] font-semibold text-muted">Escenarios de error / degradación:</span>
                    <button
                      type="button"
                      disabled={loading}
                      onClick={() => runFromForm({ precio: -5, stock_actual: -10, pack_size: 0 }, 'Entrada inválida')}
                      className="rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1 text-[11px] font-semibold text-rose-800 hover:bg-rose-100"
                    >
                      Probar entrada inválida (400)
                    </button>
                    <button
                      type="button"
                      disabled={loading}
                      onClick={() => runFromForm({ lag_1d: 9999, lag_7d: 5000 }, 'Fuera de rango OOD')}
                      className="rounded-lg border border-amber-200 bg-amber-50 px-2.5 py-1 text-[11px] font-semibold text-amber-800 hover:bg-amber-100"
                    >
                      Probar fuera de rango (OOD)
                    </button>
                    <button
                      type="button"
                      disabled={loading}
                      onClick={() => runFromForm({ simulate_failure: true }, 'Servicio ML caído')}
                      className="rounded-lg border border-orange-200 bg-orange-50 px-2.5 py-1 text-[11px] font-semibold text-orange-800 hover:bg-orange-100"
                    >
                      Simular servicio ML caído (503)
                    </button>
                  </div>
                </div>

                {/* Error de validación HTTP 400 */}
                {validationError && (
                  <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-xs text-rose-900">
                    <div className="flex items-center gap-2 font-bold text-rose-800">
                      <XCircle size={16} /> Entrada inválida rechazada (HTTP 400)
                    </div>
                    <p className="mt-1 font-medium">{validationError.message}</p>
                    <ul className="mt-2 list-disc space-y-1 pl-5 text-rose-800/90">
                      {validationError.details.map((d, idx) => (
                        <li key={idx}>{d}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {/* Error de red sin respuesta */}
                {networkError && (
                  <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-xs text-amber-900">
                    <div className="flex items-center gap-2 font-bold text-amber-800">
                      <ShieldAlert size={16} /> Modo Degradado Controlado (Sin conexión al servidor ML)
                    </div>
                    <p className="mt-1">{networkError}</p>
                    <p className="mt-1.5 font-semibold">
                      Decisión de respaldo: el tablero sigue operando con el pronóstico estadístico local y se recomienda validación visual del Jefe de Tienda.
                    </p>
                  </div>
                )}

                {/* Resultado de inferencia normal o degradada */}
                {result && (
                  <div className="space-y-3">
                    {result.degraded && (
                      <div className="rounded-xl border border-amber-300 bg-amber-50 p-3.5 text-xs text-amber-950">
                        <div className="flex items-center gap-2 font-bold text-amber-800">
                          <AlertTriangle size={16} /> DEGRADACIÓN CONTROLADA ACTIVA
                        </div>
                        <p className="mt-1">
                          <strong>Motivo:</strong> {result.degradation_reason}
                        </p>
                        <p className="mt-0.5">
                          <strong>Regla de respaldo aplicada:</strong> {result.fallback_rule}
                        </p>
                      </div>
                    )}

                    <div className={`rounded-xl border p-4 ${result.degraded ? 'border-amber-200 bg-amber-50/40' : 'border-emerald-200 bg-emerald-50/70'}`}>
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div>
                          <span className="flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wider text-emerald-800">
                            <Sparkles size={13} /> {result.degraded ? 'Resultado de Respaldo Controlado' : 'Inferencia ML PROY en Producción'}
                          </span>
                          <h3 className="text-base font-bold text-ink">
                            {result.sku} — {productById[result.producto_id]?.name || result.producto_id}
                          </h3>
                        </div>
                        <div className="flex flex-wrap gap-1.5">
                          <span className="rounded-full bg-emerald-700 px-2.5 py-0.5 text-[11px] font-bold text-white">
                            {result.model_version}
                          </span>
                          {result.mape_modelo != null && (
                            <span className="rounded-full bg-white px-2.5 py-0.5 text-[11px] font-bold text-emerald-900 border border-emerald-200">
                              MAPE {result.mape_modelo}%
                            </span>
                          )}
                        </div>
                      </div>

                      <div className="mt-3 grid grid-cols-2 gap-2 text-xs sm:grid-cols-5">
                        <div className="rounded-lg border border-emerald-100 bg-white p-2.5">
                          <div className="text-[11px] text-muted">Demanda/día</div>
                          <div className="num text-base font-bold text-ink">{result.demanda_predicha_dia} {unitLabel}</div>
                        </div>
                        <div className="rounded-lg border border-emerald-100 bg-white p-2.5">
                          <div className="text-[11px] text-muted">Stock seg. (SS)</div>
                          <div className="num text-base font-bold text-ink">{result.stock_seguridad_ss} {unitLabel}</div>
                        </div>
                        <div className="rounded-lg border border-emerald-100 bg-white p-2.5">
                          <div className="text-[11px] text-muted">Punto reorden</div>
                          <div className="num text-base font-bold text-ink">{result.punto_reorden_rop} {unitLabel}</div>
                        </div>
                        <div className="rounded-lg border border-emerald-100 bg-white p-2.5">
                          <div className="text-[11px] text-muted">Prob. quiebre</div>
                          <div className="num text-base font-bold text-ink">{probability(result.probabilidad_quiebre)}</div>
                        </div>
                        <div className="rounded-lg border border-emerald-100 bg-white p-2.5">
                          <div className="text-[11px] text-muted">Riesgo</div>
                          <div
                            className={`num text-base font-bold uppercase ${
                              result.riesgo === 'critico'
                                ? 'text-red-600'
                                : result.riesgo === 'alto'
                                ? 'text-amber-600'
                                : result.riesgo === 'medio'
                                ? 'text-yellow-700'
                                : 'text-emerald-600'
                            }`}
                          >
                            {result.riesgo}
                          </div>
                        </div>
                      </div>
                    </div>

                    {/* Explicación en lenguaje de negocio (Paso 3) */}
                    <div className="rounded-xl border border-sky-200 bg-sky-50/70 p-3.5 text-xs text-sky-950 space-y-1.5">
                      <div>
                        <strong className="text-sky-900">¿Qué significa para la tienda?</strong> {result.business_explanation}
                      </div>
                      <div>
                        <strong className="text-sky-900">¿Qué debes hacer ahora?</strong> {result.recommended_action}
                      </div>
                    </div>

                    {/* Detalles técnicos y trazabilidad */}
                    <div className="rounded-xl border border-line bg-white p-3.5 text-xs space-y-1.5">
                      <div className="flex justify-between py-0.5 border-b border-line/60">
                        <span className="text-muted">Algoritmo / Versión (SHA-256):</span>
                        <span className="font-semibold text-ink">{result.modelo} · {result.model_version}</span>
                      </div>
                      <div className="flex justify-between py-0.5 border-b border-line/60">
                        <span className="text-muted">Pedido sugerido al CD:</span>
                        <span className="font-bold text-emerald-800">
                          {result.pedido_sugerido_bultos} bultos ({result.pedido_sugerido_unidades} {unitLabel} · {money(result.costo_pedido_estimado)})
                        </span>
                      </div>
                      <div className="flex justify-between py-0.5 border-b border-line/60">
                        <span className="text-muted">Umbral aplicado:</span>
                        <span className="font-semibold text-ink">
                          NS {Math.round((result.umbral_aplicado?.nivel_servicio ?? 0.95) * 100)}% · Alto ≥ {Math.round((result.umbral_aplicado?.umbral_riesgo_alto ?? 0.5) * 100)}%
                        </span>
                      </div>
                      <div className="flex justify-between py-0.5">
                        <span className="text-muted">Registro auditable en Supabase:</span>
                        <span className={`font-semibold ${result.prediction_logged ? 'text-emerald-700' : 'text-amber-700'}`}>
                          {result.prediction_logged ? `Guardado (ID #${result.prediction_log_id})` : 'Sin conexión a BD en este entorno'}
                        </span>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                      <div className="flex items-center gap-1.5 text-[11px] text-muted">
                        <CheckCircle2 size={14} className="text-sky-600 shrink-0" />
                        <span>
                          {result.r2_modelo != null ? `R² Test = ${result.r2_modelo} · ` : ''}
                          Supervisión humana obligatoria (Ley N.° 31814).
                        </span>
                      </div>
                      <div className="flex gap-2">
                        {result.pedido_sugerido_unidades > 0 && (
                          <button
                            type="button"
                            onClick={() => {
                              setModalOpen(false);
                              openOrder([{ productId: result.producto_id, qty: result.pedido_sugerido_unidades }]);
                            }}
                            className="btn-primary text-xs"
                          >
                            <Truck size={14} /> Generar pedido sugerido
                          </button>
                        )}
                        <button type="button" onClick={() => setModalOpen(false)} className="btn-outline text-xs">
                          Cerrar
                        </button>
                      </div>
                    </div>
                  </div>
                )}
              </>
            ) : (
              /* Pestaña 2: Historial de predicciones registradas en Supabase */
              <div className="space-y-3">
                <div className="flex items-center justify-between">
                  <p className="text-xs text-muted">
                    Últimas inferencias registradas en <code className="font-mono text-ink">predicciones_ml</code> (entrada, salida, probabilidad, versión y fecha/hora).
                  </p>
                  <button type="button" onClick={loadLogs} disabled={logsLoading} className="btn-outline h-8 text-xs">
                    {logsLoading ? <Loader2 size={13} className="animate-spin" /> : <RefreshCw size={13} />} Actualizar
                  </button>
                </div>

                {logsLoading ? (
                  <div className="py-8 text-center text-xs text-muted">Consultando historial en Supabase...</div>
                ) : logs.length === 0 ? (
                  <div className="rounded-lg border border-dashed border-line p-6 text-center text-xs text-muted">
                    No hay registros disponibles o la base de datos no está conectada en este momento.
                  </div>
                ) : (
                  <div className="max-h-80 overflow-auto rounded-lg border border-line">
                    <table className="w-full text-left text-[11px]">
                      <thead className="sticky top-0 bg-page border-b border-line">
                        <tr>
                          <th className="px-2.5 py-2 font-semibold">Fecha/Hora</th>
                          <th className="px-2.5 py-2 font-semibold">SKU / Producto</th>
                          <th className="px-2.5 py-2 font-semibold text-right">Dem./día</th>
                          <th className="px-2.5 py-2 font-semibold text-right">Prob.</th>
                          <th className="px-2.5 py-2 font-semibold">Versión</th>
                          <th className="px-2.5 py-2 font-semibold">Estado</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-line bg-white">
                        {logs.map((log) => (
                          <tr key={log.id} className="hover:bg-page/40">
                            <td className="px-2.5 py-1.5 font-mono text-[10px] text-muted">
                              {(log.created_at || log.fecha_calculo || '').slice(0, 19).replace('T', ' ')}
                            </td>
                            <td className="px-2.5 py-1.5">
                              <div className="font-semibold text-ink">{log.producto_nombre || log.producto_id}</div>
                              {log.input_payload && (
                                <div className="text-[10px] text-muted truncate max-w-[190px]" title={JSON.stringify(log.input_payload)}>
                                  Input: stock={String(log.input_payload.stock_actual ?? '-')}, lag1={String(log.input_payload.lag_1d ?? '-')}
                                </div>
                              )}
                            </td>
                            <td className="px-2.5 py-1.5 num text-right font-semibold">
                              {log.demanda_predicha_dia ?? Number((log.demanda_predicha_7d / 7).toFixed(2))}
                            </td>
                            <td className="px-2.5 py-1.5 num text-right">{probability(log.probabilidad_quiebre || 0)}</td>
                            <td className="px-2.5 py-1.5 font-mono text-[10px]">{log.modelo_version}</td>
                            <td className="px-2.5 py-1.5">
                              {log.degradado ? (
                                <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-bold text-amber-800">Degradado</span>
                              ) : (
                                <span className="rounded bg-emerald-100 px-1.5 py-0.5 text-[10px] font-bold text-emerald-800">ML Real</span>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            )}
          </div>
        </Modal>
      )}
    </>
  );
}
