import { afterEach, describe, expect, it, vi } from 'vitest';
import { INITIAL_PRODUCTS } from '@/data/catalog';
import { buildMLPayloadFromProduct, predictWithMLDetailed } from './apiClient';

describe('apiClient PROY — contrato, validaciones y degradación controlada', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('construye el payload PROY completo con rezagos, estacionalidad y nivel de servicio', () => {
    const prod = INITIAL_PRODUCTS[0];
    const history = Array.from({ length: 14 }, (_, idx) => ({
      date: `2026-10-${String(idx + 1).padStart(2, '0')}`,
      units: 15 + idx,
    }));
    const payload = buildMLPayloadFromProduct(prod, history, new Date('2026-11-01T12:00:00Z').getTime(), { serviceLevel: 0.99 });
    expect(payload.producto_id).toBe(prod.id);
    expect(payload.lag_1d).toBe(28);
    expect(payload.lag_7d).toBe(22);
    expect(payload.nivel_servicio).toBe(0.99);
    expect(payload.es_feriado).toBe(1);
  });

  it('maneja correctamente HTTP 400 (entrada inválida) exponiendo detalles en español', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 400,
        json: async () => ({
          error: 'Entrada inválida',
          code: 'VALIDATION_ERROR',
          user_message: 'Datos rechazados por validación',
          details: ["El 'precio' debe ser mayor que 0 (S/)."],
        }),
      }),
    );

    const payload = buildMLPayloadFromProduct(INITIAL_PRODUCTS[0], [], Date.now());
    const res = await predictWithMLDetailed({ ...payload, precio: -5 });
    expect(res.ok).toBe(false);
    if (!res.ok && res.kind === 'validation') {
      expect(res.status).toBe(400);
      expect(res.details[0]).toContain('precio');
    } else {
      throw new Error('Se esperaba kind=validation');
    }
  });

  it('maneja HTTP 503 con payload de degradación controlada', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 503,
        json: async () => ({
          sku: '3A-FV-001',
          producto_id: 'fv-mandarina',
          demanda_predicha_dia: 20.5,
          degraded: true,
          degradation_reason: 'SERVICIO_INFERENCIA_NO_DISPONIBLE',
          fallback_rule: 'Regla manual de respaldo',
          business_explanation: 'MODO DEGRADADO ACTIVO',
          recommended_action: 'Escalar al Jefe de Tienda',
        }),
      }),
    );

    const payload = buildMLPayloadFromProduct(INITIAL_PRODUCTS[0], [], Date.now());
    const res = await predictWithMLDetailed({ ...payload, simulate_failure: true });
    expect(res.ok).toBe(false);
    if (!res.ok && res.kind === 'degraded') {
      expect(res.status).toBe(503);
      expect(res.data?.degraded).toBe(true);
    } else {
      throw new Error('Se esperaba kind=degraded');
    }
  });

  it('maneja caída de red devolviendo kind=network sin romper la interfaz', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('Failed to fetch')));
    const payload = buildMLPayloadFromProduct(INITIAL_PRODUCTS[0], [], Date.now());
    const res = await predictWithMLDetailed(payload);
    expect(res.ok).toBe(false);
    if (!res.ok) {
      expect(res.kind).toBe('network');
    }
  });
});
