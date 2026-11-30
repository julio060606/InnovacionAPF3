"""Estimación (no medición) del impacto económico del PROY - Tiendas 3A.
Todas las cifras son estimaciones con supuestos explícitos; ninguna es dato medido en la tienda.
Uso: python estimacion_impacto.py [ruta a backend/data/dataset_ventas_3a.csv]"""
import os
import sys
import json
import pandas as pd

if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CSV_PATH = sys.argv[1] if len(sys.argv) > 1 else os.path.join(BASE_DIR, "data", "dataset_ventas_3a.csv")

d = pd.read_csv(CSV_PATH)
s = d[d.origen == 'simulado']
ventas_dia = s.groupby('fecha').ingresos_soles.sum().mean()                        # S/ por día, 33 SKU (simulado)
margen = ((s.precio - s.costo) * s.unidades_vendidas).sum() / (s.precio * s.unidades_vendidas).sum()
OOS_BASE = 10.2          # % tasa de quiebre, línea base simulada APF2
PERDIDA_REF = 0.04       # 4 % de ventas perdidas con OOS promedio de 8,3 % (Gruen et al., 2002)
OOS_REF = 8.3
TC = 3.407               # S/ por US$, SBS venta 13/11/2026
perdida_pct = PERDIDA_REF * OOS_BASE / OOS_REF                                     # supuesto de proporcionalidad
venta_perdida_mes = ventas_dia * perdida_pct * 30
margen_perdido_mes = venta_perdida_mes * margen
infra_usd = {'Render Starter (0,5 CPU, 512 MB)': 7, 'Supabase Pro': 25, 'Vercel Pro (1 asiento)': 20}
infra_soles = sum(infra_usd.values()) * TC
mant_soles = 4 * 30      # supuesto del equipo: 4 h/mes a S/ 30/h
costo_mes = infra_soles + mant_soles
esc = {
    f'reduccion_{int(r * 100)}pct': {
        'tasa_quiebre_despues_pct': round(OOS_BASE * (1 - r), 2),
        'margen_recuperado_mes': round(margen_perdido_mes * r, 2),
        'beneficio_neto_mes': round(margen_perdido_mes * r - costo_mes, 2),
    }
    for r in (0.15, 0.25, 0.65)
}
print(json.dumps({
    'ventas_dia_33sku': round(float(ventas_dia), 2),
    'margen_bruto_ponderado_pct': round(float(margen * 100), 2),
    'venta_perdida_pct_estimada': round(float(perdida_pct * 100), 2),
    'venta_perdida_mes': round(float(venta_perdida_mes), 2),
    'margen_perdido_mes': round(float(margen_perdido_mes), 2),
    'infra_usd': infra_usd,
    'infra_soles_mes': round(float(infra_soles), 2),
    'mantenimiento_soles_mes': mant_soles,
    'costo_total_mes': round(float(costo_mes), 2),
    'reduccion_equilibrio_pct': round(float(costo_mes / margen_perdido_mes * 100), 1),
    'escenarios': esc,
}, indent=1, ensure_ascii=False))
