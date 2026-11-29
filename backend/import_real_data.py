"""
=============================================================================
INGESTA DE REGISTROS REALES ANONIMIZADOS (CONDICIÓN 5 - PROY)
Tiendas 3A — Sede Av. Tantamayo 1032 (SMP)

Permite incorporar registros reales anonimizados (mínimo 30 para validación,
o >= 100 adicionales para reentrenamiento y bonificación) desde:
  1) Un archivo CSV provisto por la MiPYME (con autorización / acta), o
  2) Las ventas reales capturadas en Supabase (tabla movimientos_kardex con
     tipo='VENTA' y origen='real').

REGLA DE INTEGRIDAD: Nunca etiqueta registros simulados como 'real'.
Valida rangos, ausencia de PII y consistencia antes de fusionar en
backend/data/dataset_ventas_3a.csv.
=============================================================================
"""

import os
import sys
import argparse
import pandas as pd
import numpy as np
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")
DATASET_PATH = os.path.join(DATA_DIR, "dataset_ventas_3a.csv")

load_dotenv(os.path.join(BASE_DIR, ".env"))

REQUIRED_INPUT_COLS = ['fecha', 'producto_id', 'unidades_vendidas']
PII_FORBIDDEN_COLS = {'dni', 'nombre_cliente', 'telefono', 'celular', 'correo', 'email', 'tarjeta', 'direccion'}


def cargar_catalogo_desde_dataset(df_base: pd.DataFrame) -> dict:
    """Obtiene metadatos oficiales de los 33 SKUs a partir del dataset base."""
    cat = {}
    for pid, g in df_base.groupby('producto_id'):
        row = g.iloc[-1]
        cat[pid] = {
            'sku': row['sku'],
            'producto_nombre': row['producto_nombre'],
            'categoria_id': row['categoria_id'],
            'categoria_nombre': row['categoria_nombre'],
            'precio': float(row['precio']),
            'costo': float(row['costo']),
            'unidad': row['unidad'],
        }
    return cat


def leer_reales_desde_supabase() -> pd.DataFrame:
    """Extrae ventas reales diarias agregadas desde movimientos_kardex en Supabase."""
    import psycopg2
    db_uri = os.getenv("DATABASE_URL")
    if not db_uri:
        raise RuntimeError("DATABASE_URL no definida en backend/.env.")

    conn = psycopg2.connect(db_uri)
    try:
        query = """
            SELECT
                DATE(fecha_hora AT TIME ZONE 'America/Lima') AS fecha,
                producto_id,
                SUM(cantidad) AS unidades_vendidas
            FROM movimientos_kardex
            WHERE tipo = 'VENTA' AND origen = 'real'
            GROUP BY 1, 2
            ORDER BY 1 ASC, 2 ASC;
        """
        return pd.read_sql(query, conn)
    finally:
        conn.close()


def normalizar_y_validar_reales(df_in: pd.DataFrame, catalogo: dict) -> pd.DataFrame:
    """Valida ausencia de PII, SKUs válidos y rangos numéricos positivos."""
    cols_lower = {c.lower().strip() for c in df_in.columns}
    pii_detectado = cols_lower.intersection(PII_FORBIDDEN_COLS)
    if pii_detectado:
        raise ValueError(
            f"Ley N.° 29733: Se detectaron columnas con posibles datos personales ({pii_detectado}). "
            "Anonimiza y elimina esas columnas antes de importar."
        )

    faltantes = [c for c in REQUIRED_INPUT_COLS if c not in df_in.columns]
    if faltantes:
        raise ValueError(f"Faltan columnas obligatorias en el archivo real: {faltantes}")

    registros = []
    for idx, r in df_in.iterrows():
        pid = str(r['producto_id']).strip()
        if pid not in catalogo:
            raise ValueError(f"Fila {idx + 1}: producto_id '{pid}' no pertenece al catálogo oficial de 33 SKUs.")
        unidades = float(r['unidades_vendidas'])
        if unidades < 0:
            raise ValueError(f"Fila {idx + 1}: unidades_vendidas negativas ({unidades}).")
        fecha = pd.to_datetime(r['fecha'])
        meta = catalogo[pid]
        precio = float(r['precio']) if 'precio' in df_in.columns and pd.notna(r['precio']) else meta['precio']
        costo = float(r['costo']) if 'costo' in df_in.columns and pd.notna(r['costo']) else meta['costo']
        if precio <= 0 or costo <= 0 or precio < costo:
            raise ValueError(f"Fila {idx + 1}: relación precio/costo inválida ({precio}/{costo}).")

        dow = int(fecha.weekday())
        registros.append({
            'fecha': fecha.strftime('%Y-%m-%d'),
            'producto_id': pid,
            'sku': meta['sku'],
            'producto_nombre': meta['producto_nombre'],
            'categoria_id': meta['categoria_id'],
            'categoria_nombre': meta['categoria_nombre'],
            'precio': round(precio, 2),
            'costo': round(costo, 2),
            'unidad': meta['unidad'],
            'unidades_vendidas': round(unidades, 2),
            'ingresos_soles': round(unidades * precio, 2),
            'dia_semana': dow,
            'es_fin_de_semana': dow in (4, 5, 6),
            'es_quincena': fecha.day in (15, 16, 30, 31, 1),
            'origen': 'real',
        })

    return pd.DataFrame(registros)


def main():
    parser = argparse.ArgumentParser(description="Importar registros reales anonimizados al dataset PROY.")
    parser.add_argument("--csv", type=str, help="Ruta a CSV con registros reales anonimizados de Tiendas 3A.")
    parser.add_argument("--from-supabase", action="store_true", help="Importar ventas reales capturadas en Supabase.")
    parser.add_argument("--dry-run", action="store_true", help="Solo validar sin modificar dataset_ventas_3a.csv.")
    args = parser.parse_args()

    if not args.csv and not args.from_supabase:
        parser.error("Debes indicar --csv <ruta.csv> o --from-supabase.")

    df_base = pd.read_csv(DATASET_PATH)
    catalogo = cargar_catalogo_desde_dataset(df_base)

    df_in = leer_reales_desde_supabase() if args.from_supabase else pd.read_csv(args.csv)
    if df_in.empty:
        print("⚠ No se encontraron registros reales para importar.")
        return

    df_real = normalizar_y_validar_reales(df_in, catalogo)
    print(f"✓ {len(df_real)} registros reales validados (sin PII, rangos correctos, origen='real').")
    if len(df_real) < 30:
        print(f"⚠ Aviso: se requieren al menos 30 registros reales para cumplir el mínimo de Condición 5 (actual: {len(df_real)}).")

    if args.dry_run:
        print("Modo --dry-run activo: no se escribió en dataset_ventas_3a.csv.")
        return

    # Evitar duplicados (fecha, producto_id, origen='real') y fusionar sin sobrescribir simulados previos
    df_merged = pd.concat([df_base, df_real], ignore_index=True)
    df_merged = df_merged.drop_duplicates(subset=['fecha', 'producto_id', 'origen'], keep='last')
    df_merged = df_merged.sort_values(['fecha', 'producto_id', 'origen']).reset_index(drop=True)
    df_merged.to_csv(DATASET_PATH, index=False)

    conteo = df_merged['origen'].value_counts().to_dict()
    print(f"✓ Dataset actualizado en {DATASET_PATH}: {conteo}")
    print("Siguiente paso: ejecutar 'python backend/train_model.py' para re-verificar los 7 criterios y validar caso por caso.")


if __name__ == "__main__":
    main()
