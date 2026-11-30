"""Estimación (no medición) del efecto del pronóstico en la tasa de quiebre.
Simula la política de reposición del MVP (ROP = D̂·(L+1) + SS; SS = z·std_movil_7d·√L;
pedido hasta ROP + 7·D̂ en bultos) sobre el periodo de prueba 22/10–08/11, con la demanda
observada del dataset (simulado). Solo cambia el pronóstico D̂: regla lag_7d vs. modelo PROY.
Uso: python sim_quiebres.py [ruta_backend] [cobertura_dias=7] [z=1.645]"""
import os
import re
import sys
import json
import math
import numpy as np
import pandas as pd
import joblib

if sys.stdout.encoding != 'utf-8':
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass

base = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
if base not in sys.path:
    sys.path.insert(0, base)

import train_model as tm

with open(os.path.join(base, "modelo_metadata.json"), encoding="utf-8") as f:
    meta = json.load(f)
feats = meta['features_num'] + meta['features_cat']

df = pd.read_csv(os.path.join(base, "data", "dataset_ventas_3a.csv"))
df['fecha'] = pd.to_datetime(df['fecha'])
df = df[df.origen == 'simulado']
df = tm.agregar_features_sin_fuga(df).dropna(subset=feats)

with open(os.path.join(base, "db", "migrate_and_seed.py"), encoding='utf-8') as f:
    src = f.read()

model = joblib.load(os.path.join(base, "modelo_demanda_3a.joblib"))
te = df[(df.fecha >= '2026-10-22') & (df.fecha <= '2026-11-08')].copy()
te['pred'] = np.maximum(0.1, model.predict(te[feats]))

LEAD = {'fv': 1, 'lac': 2, 'aba': 3, 'beb': 2, 'lim': 4, 'cui': 5, 'pan': 1}
packs = dict(re.findall(r'"id": "([a-z]+-[a-z]+)".*?"pack": (\d+)', src))
COVER = float(sys.argv[2]) if len(sys.argv) > 2 else 7.0
Z = float(sys.argv[3]) if len(sys.argv) > 3 else 1.645


def simular(col):
    tot_dias = quiebres = 0
    perdida_u = 0.0
    perdida_s = 0.0
    venta_s = 0.0
    inv_prom_s = []
    for pid, d in te.sort_values('fecha').groupby('producto_id'):
        L = LEAD[d.categoria_id.iloc[0]]
        pack = float(packs[pid])
        c = float(d.costo.iloc[0])
        p = float(d.precio.iloc[0])
        f0 = float(d[col].iloc[0])
        ss0 = Z * float(d.std_movil_7d.iloc[0]) * math.sqrt(L)
        stock = f0 * (L + 1) + ss0 + COVER * f0
        pipeline = []
        for i, (_, r) in enumerate(d.iterrows()):
            stock += sum(q for t, q in pipeline if t == i)
            pipeline = [(t, q) for t, q in pipeline if t != i]
            dem = float(r.unidades_vendidas)
            tot_dias += 1
            venta_s += dem * p
            if stock < dem:
                quiebres += 1
                perdida_u += dem - stock
                perdida_s += (dem - stock) * (p - c)
                stock = 0.0
            else:
                stock -= dem
            inv_prom_s.append(stock * c)
            fc = float(r[col])
            ss = Z * float(r.std_movil_7d) * math.sqrt(L)
            rop = fc * (L + 1) + ss
            pos = stock + sum(q for _, q in pipeline)
            if pos <= rop:
                q = math.ceil(max(0.0, rop + COVER * fc - pos) / pack) * pack
                if q > 0:
                    pipeline.append((i + L, q))
    return dict(
        dias_sku=tot_dias,
        dias_con_quiebre=quiebres,
        tasa_quiebre_pct=round(100 * quiebres / tot_dias, 2),
        unidades_perdidas=round(perdida_u, 1),
        margen_perdido_soles=round(perdida_s, 2),
        inventario_promedio_soles=round(float(np.mean(inv_prom_s)) * 33, 2),
    )


te['regla'] = np.maximum(0.1, te['lag_7d'])
res = {'regla_lag7d': simular('regla'), 'modelo_proy': simular('pred')}
print(json.dumps(res, indent=1, ensure_ascii=False))
