"""
Verificador de reproducibilidad de inicio a fin para el Notebook PROY:
backend/PROY_TD_Grupo3_ML_Innovacion.ipynb
"""

import json
import os
import sys
import traceback

sys.stdout.reconfigure(encoding='utf-8', line_buffering=True)

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
plt.show = lambda *args, **kwargs: None

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
nb_path = os.path.join(BASE_DIR, "PROY_TD_Grupo3_ML_Innovacion.ipynb")

with open(nb_path, "r", encoding="utf-8") as f:
    nb = json.load(f)

code_cells = [c for c in nb["cells"] if c["cell_type"] == "code"]
print(f"Total celdas en {os.path.basename(nb_path)}: {len(nb['cells'])} ({len(code_cells)} de código)\n")

os.chdir(BASE_DIR)
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

global_scope = {"__file__": nb_path, "__name__": "__main__", "plt": plt}
local_scope = {}

all_passed = True
for idx, cell in enumerate(code_cells, start=1):
    code = "".join(cell["source"])
    print("=" * 70)
    print(f"EJECUTANDO CELDA DE CÓDIGO #{idx}/{len(code_cells)}")
    print("=" * 70)
    try:
        exec(code, global_scope, local_scope)
        global_scope.update(local_scope)
        print(f"[OK] Celda #{idx} ejecutada sin errores.\n")
    except Exception as e:
        print(f"[ERROR CRÍTICO] Falló en Celda #{idx}: {e}\n")
        traceback.print_exc()
        all_passed = False
        break

if all_passed:
    print("=" * 70)
    print("✓ TODAS LAS CELDAS DEL NOTEBOOK PROY EJECUTARON AL 100% SIN ERRORES.")
    print("=" * 70)
    sys.exit(0)
else:
    print("✗ Hubo fallos al ejecutar el notebook PROY.")
    sys.exit(1)
