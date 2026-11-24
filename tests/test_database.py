"""
Suite de pruebas unitarias para database.py:
Verifica tablas, claves foráneas, índices UNIQUE/B-tree y disparadores (Triggers).
"""

import unittest
import sqlite3
import tempfile
from pathlib import Path
from datetime import date, timedelta

from src.database.database import init_db, get_connection, hash_password


class TestDatabase(unittest.TestCase):
    def setUp(self):
        # Crear base de datos temporal en memoria/archivo efímero
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_gacri.db"
        self.conn = init_db(self.db_path)
        self.cur = self.conn.cursor()

    def tearDown(self):
        self.conn.close()
        self.temp_dir.cleanup()

    def test_01_foreign_keys_and_seed(self):
        """Verifica que PRAGMA foreign_keys esté activo y los datos semilla existan."""
        self.cur.execute("PRAGMA foreign_keys;")
        fk_status = self.cur.fetchone()[0]
        self.assertEqual(fk_status, 1, "Foreign keys deben estar habilitadas")

        # Verificar admin creado
        self.cur.execute("SELECT username, rol FROM usuarios WHERE username = 'admin'")
        admin = self.cur.fetchone()
        self.assertIsNotNone(admin)
        self.assertEqual(admin["rol"], "COORDINADOR")

        # Verificar categorías
        self.cur.execute("SELECT COUNT(*) FROM categorias_incidencias")
        cat_count = self.cur.fetchone()[0]
        self.assertGreaterEqual(cat_count, 5)

        # Verificar dataset inicial ML
        self.cur.execute("SELECT COUNT(*) FROM incidencias_dataset_ml")
        ml_count = self.cur.fetchone()[0]
        self.assertGreater(ml_count, 10)

    def test_02_unique_index_prevent_duplicates(self):
        """Verifica que los UNIQUE INDEX impidan registros duplicados."""
        # Usuario duplicado
        with self.assertRaises(sqlite3.IntegrityError):
            self.cur.execute("""
                INSERT INTO usuarios (username, password_hash, rol, nombre_completo)
                VALUES ('admin', 'hash', 'DOCENTE', 'Otro Admin')
            """)

        # Categoría duplicada
        with self.assertRaises(sqlite3.IntegrityError):
            self.cur.execute("""
                INSERT INTO categorias_incidencias (nombre, descripcion)
                VALUES ('Electricidad', 'Duplicado')
            """)

    def test_03_trigger_valida_asistencia_fecha_futura(self):
        """Verifica que el trigger bloquee asistencias con fecha futura."""
        # Crear sección
        self.cur.execute("""
            INSERT INTO secciones (grado_ano, seccion, periodo_academico)
            VALUES ('1er Año', 'A', '2026-2027')
        """)
        seccion_id = self.cur.lastrowid

        # Obtener id de admin
        self.cur.execute("SELECT id FROM usuarios WHERE username = 'admin'")
        user_id = self.cur.fetchone()[0]

        # Intentar insertar asistencia de mañana
        fecha_futura = (date.today() + timedelta(days=2)).isoformat()
        with self.assertRaises(sqlite3.DatabaseError) as ctx:
            self.cur.execute("""
                INSERT INTO asistencias (seccion_id, fecha, registrado_por)
                VALUES (?, ?, ?)
            """, (seccion_id, fecha_futura, user_id))
        self.assertIn("No se permite registrar asistencia con fecha futura", str(ctx.exception))

    def test_04_trigger_valida_estudiante_seccion_asistencia(self):
        """Verifica que el trigger impida pasar asistencia a un estudiante de otra sección."""
        # Crear dos secciones
        self.cur.execute("INSERT INTO secciones (grado_ano, seccion, periodo_academico) VALUES ('1er Año', 'A', '2026')")
        sec_a = self.cur.lastrowid
        self.cur.execute("INSERT INTO secciones (grado_ano, seccion, periodo_academico) VALUES ('1er Año', 'B', '2026')")
        sec_b = self.cur.lastrowid

        # Crear estudiante en sección B
        self.cur.execute("""
            INSERT INTO estudiantes (cedula_escolar, nombres, apellidos, seccion_id, representante_nombre, representante_telefono)
            VALUES ('EST-001', 'Juan', 'Perez', ?, 'Maria Perez', '04141234567')
        """, (sec_b,))
        est_id = self.cur.lastrowid

        # Crear asistencia para sección A hoy
        hoy = date.today().isoformat()
        self.cur.execute("SELECT id FROM usuarios WHERE username = 'admin'")
        user_id = self.cur.fetchone()[0]

        self.cur.execute("INSERT INTO asistencias (seccion_id, fecha, registrado_por) VALUES (?, ?, ?)",
                         (sec_a, hoy, user_id))
        asistencia_a = self.cur.lastrowid

        # Intentar asociar estudiante de sección B a la asistencia de sección A
        with self.assertRaises(sqlite3.DatabaseError) as ctx:
            self.cur.execute("""
                INSERT INTO asistencia_detalles (asistencia_id, estudiante_id, estado)
                VALUES (?, ?, 'PRESENTE')
            """, (asistencia_a, est_id))
        self.assertIn("El estudiante no pertenece a la sección", str(ctx.exception))

    def test_05_trigger_auditoria_y_sync_incidencias(self):
        """Verifica auditoría al cambiar estado y auto-sync al resolver."""
        self.cur.execute("SELECT id FROM usuarios WHERE username = 'admin'")
        user_id = self.cur.fetchone()[0]
        self.cur.execute("SELECT id FROM categorias_incidencias WHERE nombre = 'Electricidad'")
        cat_id = self.cur.fetchone()[0]

        # 1. Crear incidencia
        self.cur.execute("""
            INSERT INTO incidencias (codigo, titulo, descripcion, ubicacion, categoria_id, reportado_por, estado)
            VALUES ('INC-001', 'Toma corriente quemado', 'Humo en el enchufe', 'Aula 1', ?, ?, 'REPORTADA')
        """, (cat_id, user_id))
        inc_id = self.cur.lastrowid

        # 2. Cambiar a EN_PROCESO -> Trigger de auditoría debe registrar
        self.cur.execute("UPDATE incidencias SET estado = 'EN_PROCESO' WHERE id = ?", (inc_id,))
        self.cur.execute("SELECT * FROM auditoria_incidencias WHERE incidencia_id = ?", (inc_id,))
        audit = self.cur.fetchone()
        self.assertIsNotNone(audit)
        self.assertEqual(audit["estado_anterior"], "REPORTADA")
        self.assertEqual(audit["estado_nuevo"], "EN_PROCESO")

        # 3. Validación: No se puede pasar a RESUELTA sin notas_resolucion
        with self.assertRaises(sqlite3.DatabaseError) as ctx:
            self.cur.execute("UPDATE incidencias SET estado = 'RESUELTA', notas_resolucion = '' WHERE id = ?", (inc_id,))
        self.assertIn("requiere especificar notas de resolución", str(ctx.exception))

        # 4. Pasar a RESUELTA con notas -> Trigger debe auto-sincronizar resuelta_en
        self.cur.execute("""
            UPDATE incidencias 
            SET estado = 'RESUELTA', notas_resolucion = 'Se sustituyó el tomacorriente por uno nuevo' 
            WHERE id = ?
        """, (inc_id,))
        self.cur.execute("SELECT resuelta_en FROM incidencias WHERE id = ?", (inc_id,))
        inc_actualizada = self.cur.fetchone()
        self.assertIsNotNone(inc_actualizada["resuelta_en"], "El trigger debió asignar timestamp automático")

    def test_06_trigger_sync_dataset_ml_on_confirmation(self):
        """Verifica que confirmar una sugerencia de IA alimente automáticamente incidencias_dataset_ml."""
        self.cur.execute("SELECT id FROM usuarios WHERE username = 'admin'")
        user_id = self.cur.fetchone()[0]
        self.cur.execute("SELECT id FROM categorias_incidencias WHERE nombre = 'Mobiliario'")
        cat_mob = self.cur.fetchone()[0]

        # Crear incidencia sugerida por IA no confirmada
        self.cur.execute("""
            INSERT INTO incidencias (
                codigo, titulo, descripcion, ubicacion, categoria_id, 
                categoria_sugerida_ia_id, confirmada_ia, reportado_por, estado
            ) VALUES (
                'INC-002', 'Pupitre desarmado', 'Falta tornillo y tabla suelta', 'Salón 2',
                ?, ?, 0, ?, 'REPORTADA'
            )
        """, (cat_mob, cat_mob, user_id))
        inc_id = self.cur.lastrowid

        # Confirmación humana
        self.cur.execute("""
            UPDATE incidencias 
            SET confirmada_ia = 1 
            WHERE id = ?
        """, (inc_id,))

        # Verificar que se insertó en dataset ML automáticamente
        self.cur.execute("""
            SELECT * FROM incidencias_dataset_ml 
            WHERE incidencia_id = ?
        """, (inc_id,))
        ml_row = self.cur.fetchone()
        self.assertIsNotNone(ml_row, "El trigger debió insertar el registro en el dataset ML")
        self.assertEqual(ml_row["categoria_id"], cat_mob)
        self.assertEqual(ml_row["origen"], "CONFIRMACION_HUMANA")

    def test_07_trigger_bloqueo_incidencia_descartada(self):
        """Verifica que una incidencia descartada no pueda reabrirse ni modificarse de estado."""
        self.cur.execute("SELECT id FROM usuarios WHERE username = 'admin'")
        user_id = self.cur.fetchone()[0]
        self.cur.execute("SELECT id FROM categorias_incidencias LIMIT 1")
        cat_id = self.cur.fetchone()[0]

        self.cur.execute("""
            INSERT INTO incidencias (codigo, titulo, descripcion, ubicacion, categoria_id, reportado_por, estado)
            VALUES ('INC-003', 'Falsa alarma', 'No había nada', 'Patio', ?, ?, 'DESCARTADA')
        """, (cat_id, user_id))
        inc_id = self.cur.lastrowid

        # Intentar reabrir a REPORTADA
        with self.assertRaises(sqlite3.DatabaseError) as ctx:
            self.cur.execute("UPDATE incidencias SET estado = 'REPORTADA' WHERE id = ?", (inc_id,))
        self.assertIn("cierre definitivo y no puede reabrirse", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
