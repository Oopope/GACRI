"""
Suite de pruebas para la capa de base de datos PostgreSQL de GACRI.

Incluye:
1. Pruebas unitarias offline (siempre ejecutables): exportaciones, hashing PBKDF2,
   lectura de configuración por variables de entorno e integridad de schema_postgres.sql.
2. Pruebas de integración contra PostgreSQL real (se ejecutan automáticamente cuando
   psycopg2-binary está instalado y hay un servidor PostgreSQL accesible).
"""

from __future__ import annotations

import os
import re
import unittest
from datetime import date, time
from unittest.mock import patch

import database as root_db
from src.database import (
    SCHEMA_PATH,
    SCHEMA_SQL,
    get_connection,
    get_db_config,
    hash_password,
    init_db,
    seed_initial_data,
    verify_password,
)

try:
    import psycopg2
except ImportError:  # pragma: no cover
    psycopg2 = None


def _postgres_available() -> bool:
    """Comprueba si psycopg2 está disponible y si responde una instancia PostgreSQL."""
    if psycopg2 is None:
        return False
    dsn = os.getenv("TEST_DATABASE_URL")
    try:
        conn = get_connection(dsn)
        conn.close()
        return True
    except Exception:
        return False


class TestDatabaseModuleAndSchema(unittest.TestCase):
    """Pruebas unitarias que validan el módulo Python y el DDL PostgreSQL sin requerir servidor activo."""

    def test_01_expected_exports_and_schema_file(self):
        """Verifica que database.py y src.database expongan las funciones requeridas."""
        for attr in (
            "get_connection",
            "init_db",
            "hash_password",
            "verify_password",
            "SCHEMA_SQL",
            "seed_initial_data",
            "get_db_config",
        ):
            self.assertTrue(hasattr(root_db, attr), f"Falta exportar {attr} en database.py")

        self.assertTrue(SCHEMA_PATH.exists(), "Debe existir data/schema_postgres.sql")
        self.assertGreater(len(SCHEMA_SQL), 1000)

    def test_02_password_hashing_and_verification(self):
        """Verifica PBKDF2-HMAC-SHA256 con sal única por hash y verificación segura."""
        h1 = hash_password("admin123")
        h2 = hash_password("admin123")

        self.assertNotEqual(h1, h2, "Cada llamada debe generar una sal aleatoria distinta")
        self.assertTrue(h1.startswith("pbkdf2_sha256$100000$"))
        self.assertTrue(verify_password("admin123", h1))
        self.assertTrue(verify_password("admin123", h2))
        self.assertFalse(verify_password("clave_erronea", h1))
        self.assertFalse(verify_password("admin123", "formato_invalido"))

        with self.assertRaises(ValueError):
            hash_password("")

    def test_03_db_config_from_env(self):
        """Verifica prioridad de DATABASE_URL y respaldo con DB_HOST/DB_PORT/DB_NAME."""
        with patch.dict(
            os.environ,
            {
                "DATABASE_URL": "postgresql://gacri_user:secret@db.local:5433/gacri_prod",
                "DB_HOST": "ignored",
            },
            clear=False,
        ):
            cfg = get_db_config()
            self.assertEqual(cfg["dsn"], "postgresql://gacri_user:secret@db.local:5433/gacri_prod")

        env_sin_url = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
        env_sin_url.update(
            {
                "DB_HOST": "127.0.0.1",
                "DB_PORT": "5434",
                "DB_NAME": "gacri_test",
                "DB_USER": "tester",
                "DB_PASSWORD": "pw",
                "DB_SSLMODE": "disable",
            }
        )
        with patch.dict(os.environ, env_sin_url, clear=True):
            cfg = get_db_config()
            self.assertEqual(cfg["host"], "127.0.0.1")
            self.assertEqual(cfg["port"], 5434)
            self.assertEqual(cfg["dbname"], "gacri_test")
            self.assertEqual(cfg["user"], "tester")
            self.assertEqual(cfg["password"], "pw")
            self.assertEqual(cfg["sslmode"], "disable")

    def test_04_schema_contains_all_tables_indexes_and_triggers(self):
        """Verifica presencia de las 11 tablas, índices clave y triggers en schema_postgres.sql."""
        expected_tables = [
            "usuarios",
            "jornadas",
            "asistencias",
            "justificativos",
            "comunicados",
            "mensajes",
            "notificaciones",
            "categorias_incidencias",
            "incidencias",
            "historial_incidencias",
            "auditoria_sistema",
        ]
        for table in expected_tables:
            self.assertRegex(
                SCHEMA_SQL,
                rf"CREATE TABLE IF NOT EXISTS {table}\b",
                f"Falta la tabla {table} en schema_postgres.sql",
            )

        expected_indexes = [
            "uq_idx_usuarios_cedula",
            "uq_idx_usuarios_correo",
            "idx_usuarios_rol_activo",
            "uq_idx_asistencias_jornada_usuario",
            "idx_asistencias_usuario_hora",
            "idx_jornadas_fecha_horario",
            "idx_incidencias_estado_fecha",
            "idx_incidencias_prioridad_estado",
            "idx_incidencias_categoria_fecha",
            "idx_incidencias_activas_parcial",
            "idx_notificaciones_usuario_leido",
            "idx_notificaciones_no_leidas_parcial",
        ]
        for idx in expected_indexes:
            self.assertIn(idx, SCHEMA_SQL, f"Falta el índice {idx}")

        expected_triggers = [
            "trg_usuarios_updated_at",
            "trg_jornadas_updated_at",
            "trg_asistencias_updated_at",
            "trg_justificativos_updated_at",
            "trg_comunicados_updated_at",
            "trg_incidencias_updated_at",
            "trg_auditoria_incidencias",
            "trg_auditoria_asistencias",
            "trg_validar_jornada",
            "trg_validar_asistencia",
            "trg_validar_incidencia",
            "trg_validar_revision_justificativo",
            "trg_sync_incidencia_historial_notificacion",
            "trg_sync_justificativo_estado",
            "trg_notificar_asistencia_evento",
            "trg_notificar_mensaje_nuevo",
        ]
        for trg in expected_triggers:
            self.assertRegex(
                SCHEMA_SQL,
                rf"CREATE TRIGGER {trg}\b",
                f"Falta el trigger {trg} en schema_postgres.sql",
            )

        # Verifica que no queden restos de sintaxis SQLite
        self.assertNotIn("AUTOINCREMENT", SCHEMA_SQL.upper())
        self.assertNotIn("PRAGMA", SCHEMA_SQL.upper())
        self.assertNotIn("RAISE(ABORT", SCHEMA_SQL.upper())

        # Verifica uso de JSONB en auditoría y cláusulas WHERE en índices parciales
        self.assertIn("JSONB", SCHEMA_SQL)
        partial_indexes = re.findall(r"CREATE INDEX IF NOT EXISTS .*?WHERE\s+[^;]+;", SCHEMA_SQL, re.S)
        self.assertGreaterEqual(len(partial_indexes), 4)

    def test_05_init_db_and_seed_flow_with_mock_connection(self):
        """Verifica que init_db y seed_initial_data ejecuten sus consultas y parámetros sin errores."""
        executed: list[tuple[str, tuple | None]] = []

        class FakeCursor:
            def __init__(self):
                self._last_sql = ""

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def execute(self, sql, params=None):
                self._last_sql = sql
                executed.append((sql, params))
                if params is not None:
                    placeholder_count = sql.count("%s")
                    self.test_len = len(params)
                    assert placeholder_count == len(params), (
                        f"Desajuste de parámetros ({placeholder_count} != {len(params)}) en: {sql}"
                    )

            def fetchone(self):
                if "COUNT(*)" in self._last_sql:
                    return {"total": 0}
                return {"id": 1}

            def fetchall(self):
                if "FROM usuarios" in self._last_sql:
                    return [
                        {"id": 1, "rol": "administrador"},
                        {"id": 2, "rol": "coordinador"},
                        {"id": 3, "rol": "docente"},
                        {"id": 4, "rol": "supervisor"},
                        {"id": 5, "rol": "estudiante"},
                        {"id": 6, "rol": "personal"},
                    ]
                if "FROM categorias_incidencias" in self._last_sql:
                    return [
                        {"id": 1, "nombre": "Infraestructura"},
                        {"id": 2, "nombre": "Equipos"},
                        {"id": 3, "nombre": "Redes"},
                        {"id": 4, "nombre": "Servicios Básicos"},
                        {"id": 5, "nombre": "Seguridad"},
                    ]
                if "INTO jornadas" in self._last_sql:
                    return [{"id": 10}, {"id": 11}]
                if "INTO asistencias" in self._last_sql:
                    return [
                        {"id": 20, "usuario_id": 5, "estado": "presente"},
                        {"id": 21, "usuario_id": 6, "estado": "ausente"},
                        {"id": 22, "usuario_id": 3, "estado": "retardo"},
                    ]
                if "INTO justificativos" in self._last_sql:
                    return [{"id": 30}, {"id": 31}]
                if "INTO incidencias" in self._last_sql:
                    return [
                        {"id": 40, "codigo_ticket": "INC-2026-0001"},
                        {"id": 41, "codigo_ticket": "INC-2026-0002"},
                        {"id": 42, "codigo_ticket": "INC-2026-0003"},
                    ]
                return []

        class FakeConnection:
            def __init__(self):
                self.committed = False
                self.rolled_back = False

            def cursor(self):
                return FakeCursor()

            def commit(self):
                self.committed = True

            def rollback(self):
                self.rolled_back = True

            def close(self):
                pass

        fake_conn = FakeConnection()
        with patch("src.database.database.get_connection", return_value=fake_conn):
            conn = init_db(with_seed=True)

        self.assertIs(conn, fake_conn)
        self.assertTrue(fake_conn.committed)
        self.assertFalse(fake_conn.rolled_back)
        self.assertEqual(executed[0][0], SCHEMA_SQL)
        self.assertGreater(len(executed), 15)


@unittest.skipUnless(
    _postgres_available(),
    "Servidor PostgreSQL no disponible o psycopg2-binary no instalado en este entorno.",
)
class TestPostgresIntegration(unittest.TestCase):
    """Pruebas de integración reales sobre PostgreSQL para validar índices y triggers."""

    @classmethod
    def setUpClass(cls):
        cls.dsn = os.getenv("TEST_DATABASE_URL")
        cls.conn = init_db(cls.dsn, with_seed=True)
        cls.conn.autocommit = False

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()

    def tearDown(self):
        self.conn.rollback()

    def test_01_seed_populated_and_triggers_worked(self):
        """Comprueba datos semilla, historial, notificaciones y auditoría generados por triggers."""
        with self.conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS c FROM usuarios")
            self.assertGreaterEqual(cur.fetchone()["c"], 6)

            cur.execute("SELECT COUNT(*) AS c FROM categorias_incidencias")
            self.assertGreaterEqual(cur.fetchone()["c"], 5)

            # El justificativo aprobado en el seed debió pasar la asistencia del personal a 'justificado'
            cur.execute(
                """
                SELECT a.estado
                  FROM asistencias a
                  JOIN usuarios u ON u.id = a.usuario_id
                 WHERE u.rol = 'personal'
                 LIMIT 1
                """
            )
            row = cur.fetchone()
            self.assertIsNotNone(row)
            self.assertEqual(row["estado"], "justificado")

            # Auditoría JSONB automática registrada
            cur.execute("SELECT COUNT(*) AS c FROM auditoria_sistema WHERE tabla_nombre = 'incidencias'")
            self.assertGreaterEqual(cur.fetchone()["c"], 3)

            # Historial y notificaciones automáticas
            cur.execute("SELECT COUNT(*) AS c FROM historial_incidencias")
            self.assertGreaterEqual(cur.fetchone()["c"], 3)

            cur.execute("SELECT COUNT(*) AS c FROM notificaciones")
            self.assertGreaterEqual(cur.fetchone()["c"], 4)

    def test_02_trigger_valida_jornada_horario_invalido(self):
        """Impide crear jornada cuando hora_fin <= hora_inicio."""
        with self.conn.cursor() as cur:
            cur.execute("SELECT id FROM usuarios WHERE rol = 'docente' LIMIT 1")
            docente_id = cur.fetchone()["id"]

            with self.assertRaises(psycopg2.Error) as ctx:
                cur.execute(
                    """
                    INSERT INTO jornadas (nombre, tipo, fecha, hora_inicio, hora_fin, ubicacion, responsable_id)
                    VALUES ('Jornada inválida', 'clase', %s, %s, %s, 'Aula 2', %s)
                    """,
                    (date.today(), time(10, 0), time(9, 0), docente_id),
                )
            self.assertIn("hora_fin", str(ctx.exception))

    def test_03_trigger_valida_asistencia_en_jornada_cerrada(self):
        """Impide registrar asistencia en una jornada cerrada o inactiva."""
        with self.conn.cursor() as cur:
            cur.execute("SELECT id FROM usuarios WHERE rol = 'docente' LIMIT 1")
            docente_id = cur.fetchone()["id"]
            cur.execute("SELECT id FROM usuarios WHERE rol = 'estudiante' LIMIT 1")
            estudiante_id = cur.fetchone()["id"]

            cur.execute(
                """
                INSERT INTO jornadas (nombre, tipo, fecha, hora_inicio, hora_fin, ubicacion, responsable_id, estado, activa)
                VALUES ('Jornada cerrada test', 'clase', %s, %s, %s, 'Aula 9', %s, 'cerrada', FALSE)
                RETURNING id
                """,
                (date.today(), time(8, 0), time(9, 30), docente_id),
            )
            jornada_cerrada_id = cur.fetchone()["id"]

            with self.assertRaises(psycopg2.Error) as ctx:
                cur.execute(
                    """
                    INSERT INTO asistencias (usuario_id, jornada_id, estado)
                    VALUES (%s, %s, 'presente')
                    """,
                    (estudiante_id, jornada_cerrada_id),
                )
            self.assertIn("inactiva", str(ctx.exception))

    def test_04_trigger_valida_cierre_incidencia_sin_comentario(self):
        """Impide cerrar una incidencia sin comentario_resolucion."""
        with self.conn.cursor() as cur:
            cur.execute("SELECT id FROM incidencias WHERE estado = 'abierta' LIMIT 1")
            inc_id = cur.fetchone()["id"]

            with self.assertRaises(psycopg2.Error) as ctx:
                cur.execute(
                    "UPDATE incidencias SET estado = 'cerrada', comentario_resolucion = '   ' WHERE id = %s",
                    (inc_id,),
                )
            self.assertIn("comentario de resolución", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
