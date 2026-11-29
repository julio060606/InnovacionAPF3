-- ====================================================================
-- ENDURECIMIENTO DE SEGURIDAD Y SEUDONIMIZACIÓN (R1 - LEY N.° 29733)
-- Activa Row Level Security (RLS) en las 6 tablas de Supabase y
-- reemplaza nombres de pila iniciales en movimientos_kardex por roles.
-- ====================================================================

ALTER TABLE categorias ENABLE ROW LEVEL SECURITY;
ALTER TABLE productos ENABLE ROW LEVEL SECURITY;
ALTER TABLE historial_ventas ENABLE ROW LEVEL SECURITY;
ALTER TABLE movimientos_kardex ENABLE ROW LEVEL SECURITY;
ALTER TABLE ordenes_compra ENABLE ROW LEVEL SECURITY;
ALTER TABLE predicciones_ml ENABLE ROW LEVEL SECURITY;

-- Seudonimizar registros de prueba iniciales (sin nombres de pila)
UPDATE movimientos_kardex
SET usuario = 'Operador Reposición 3A'
WHERE id IN ('MV-INIT-002', 'MV-INIT-004');

UPDATE movimientos_kardex
SET usuario = 'Operador Almacén 3A'
WHERE id = 'MV-INIT-003';
