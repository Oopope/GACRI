"""
Módulo de Base de Datos - Sistema GACRI
Gestión de asistencia, comunicación y reporte de incidencias sobre PostgreSQL,
con soporte para variables de entorno (.env), índices B-Tree y triggers PL/pgSQL.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from datetime import date, time
from pathlib import Path
from typing import Any

try:
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - fallback si aún no se instala python-dotenv
    load_dotenv = None

try:
    import psycopg2
    from psycopg2.extras import RealDictCursor
except ImportError:  # pragma: no cover - fallback si aún no se instala psycopg2-binary
    psycopg2 = None
    RealDictCursor = None

# Rutas estándar del proyecto
BASE_DIR = Path(__file__).resolve().parent.parent.parent
DATA_DIR = BASE_DIR / "data"
SCHEMA_PATH = DATA_DIR / "schema_postgres.sql"

# Cargar esquema SQL desde la única fuente de verdad (data/schema_postgres.sql)
SCHEMA_SQL = SCHEMA_PATH.read_text(encoding="utf-8")


def _load_env() -> None:
    """Carga variables de entorno desde .env en la raíz del proyecto si existe."""
    if load_dotenv is not None:
        env_file = BASE_DIR / ".env"
        if env_file.exists():
            load_dotenv(dotenv_path=env_file, override=False)


def get_db_config() -> dict[str, Any]:
    """
    Obtiene los parámetros de conexión a PostgreSQL desde variables de entorno.
    Prioriza DATABASE_URL; de lo contrario usa DB_* o PG*.
    """
    _load_env()

    database_url = os.getenv("DATABASE_URL")
    if database_url:
        return {"dsn": database_url}

    return {
        "host": os.getenv("DB_HOST", os.getenv("PGHOST", "localhost")),
        "port": int(os.getenv("DB_PORT", os.getenv("PGPORT", "5432"))),
        "dbname": os.getenv("DB_NAME", os.getenv("PGDATABASE", "gacri")),
        "user": os.getenv("DB_USER", os.getenv("PGUSER", "postgres")),
        "password": os.getenv("DB_PASSWORD", os.getenv("PGPASSWORD", "postgres")),
        "sslmode": os.getenv("DB_SSLMODE", os.getenv("PGSSLMODE", "prefer")),
    }


def hash_password(password: str, iterations: int = 100_000) -> str:
    """
    Genera un hash seguro PBKDF2-HMAC-SHA256 con sal aleatoria por usuario.
    Formato retornado: pbkdf2_sha256$<iteraciones>$<sal_hex>$<hash_hex>
    """
    if not password:
        raise ValueError("La contraseña no puede estar vacía.")
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        iterations,
    ).hex()
    return f"pbkdf2_sha256${iterations}${salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verifica una contraseña en texto plano contra el hash almacenado."""
    try:
        algorithm, iter_str, salt, expected_digest = stored_hash.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
    except ValueError:
        return False

    computed_digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        iterations,
    ).hex()
    return hmac.compare_digest(computed_digest, expected_digest)


def get_connection(dsn: str | None = None, *, autocommit: bool = False):
    """
    Retorna una conexión activa a PostgreSQL usando psycopg2 y RealDictCursor
    para acceder a columnas por nombre (similar a dict).
    """
    if psycopg2 is None:
        raise RuntimeError(
            "El paquete 'psycopg2-binary' no está instalado. "
            "Instala las dependencias con: pip install -r requirements.txt"
        )

    if dsn:
        conn = psycopg2.connect(dsn, cursor_factory=RealDictCursor)
    else:
        config = get_db_config()
        if "dsn" in config:
            conn = psycopg2.connect(config["dsn"], cursor_factory=RealDictCursor)
        else:
            conn = psycopg2.connect(cursor_factory=RealDictCursor, **config)

    conn.autocommit = autocommit
    return conn


def _seed_usuarios_y_categorias(cur) -> tuple[dict[str, int], dict[str, int]]:
    """Inserta usuarios iniciales (todos los roles) y categorías de incidencias."""
    usuarios_semilla = [
        ("V-10000001", "Carlos", "Mendoza", "admin@gacri.edu.ve", hash_password("admin123"), "administrador"),
        ("V-12345678", "Elena", "Rivas", "coordinacion@gacri.edu.ve", hash_password("coord123"), "coordinador"),
        ("V-15678901", "Luis", "Fernández", "lfernandez@gacri.edu.ve", hash_password("docente123"), "docente"),
        ("V-16789012", "Marta", "Castillo", "mcastillo@gacri.edu.ve", hash_password("super123"), "supervisor"),
        ("V-30111222", "Ana", "Pérez", "aperez@gacri.edu.ve", hash_password("est123"), "estudiante"),
        ("V-18999000", "José", "Gutiérrez", "jgutierrez@gacri.edu.ve", hash_password("personal123"), "personal"),
    ]
    for cedula, nombres, apellidos, correo, pwd_hash, rol in usuarios_semilla:
        cur.execute(
            """
            INSERT INTO usuarios (cedula, nombres, apellidos, correo, password_hash, rol, activo)
            VALUES (%s, %s, %s, %s, %s, %s, TRUE)
            ON CONFLICT (cedula) DO NOTHING
            """,
            (cedula, nombres, apellidos, correo, pwd_hash, rol),
        )

    cur.execute("SELECT id, rol FROM usuarios")
    users_by_role = {row["rol"]: row["id"] for row in cur.fetchall()}

    categorias = [
        ("Infraestructura", "Paredes, techos, pisos, puertas, ventanas y áreas comunes."),
        ("Equipos", "Computadoras, proyectores, impresoras, mobiliario y equipos de laboratorio."),
        ("Redes", "Conectividad Wi-Fi, cableado estructurado, switches y acceso a internet."),
        ("Servicios Básicos", "Electricidad, agua potable, plomería, iluminación y climatización."),
        ("Seguridad", "Cerraduras, iluminación exterior, cámaras, extintores y control de acceso."),
    ]
    for nombre, descripcion in categorias:
        cur.execute(
            """
            INSERT INTO categorias_incidencias (nombre, descripcion, activo)
            VALUES (%s, %s, TRUE)
            ON CONFLICT (LOWER(nombre)) DO NOTHING
            """,
            (nombre, descripcion),
        )

    cur.execute("SELECT id, nombre FROM categorias_incidencias")
    categories_by_name = {row["nombre"]: row["id"] for row in cur.fetchall()}
    return users_by_role, categories_by_name


def seed_initial_data(conn) -> None:
    """
    Inserta datos semilla de prueba en todos los módulos y ejercita los triggers
    de validación, auditoría y sincronización automática.
    """
    with conn.cursor() as cur:
        users, cats = _seed_usuarios_y_categorias(cur)

        # 1. Jornadas (ejercita trg_validar_jornada)
        cur.execute("SELECT COUNT(*) AS total FROM jornadas")
        if cur.fetchone()["total"] == 0:
            hoy = date.today()
            cur.execute(
                """
                INSERT INTO jornadas (nombre, tipo, fecha, hora_inicio, hora_fin, ubicacion, responsable_id, estado, activa)
                VALUES
                    (%s, 'clase', %s, %s, %s, %s, %s, 'en_curso', TRUE),
                    (%s, 'turno', %s, %s, %s, %s, %s, 'programada', TRUE)
                RETURNING id
                """,
                (
                    "Clase de Informática - 3er Año A", hoy, time(7, 30), time(9, 0), "Laboratorio 1", users["docente"],
                    "Turno Matutino - Mantenimiento y Control", hoy, time(7, 0), time(13, 0), "Planta Baja", users["supervisor"],
                ),
            )
            jornadas_ids = [row["id"] for row in cur.fetchall()]
            jornada_clase_id, jornada_turno_id = jornadas_ids[0], jornadas_ids[1]

            # 2. Asistencias (ejercita trg_validar_asistencia, trg_auditoria_asistencias y trg_notificar_asistencia_evento)
            cur.execute(
                """
                INSERT INTO asistencias (usuario_id, jornada_id, estado, observaciones)
                VALUES
                    (%s, %s, 'presente', 'Ingreso puntual al laboratorio'),
                    (%s, %s, 'ausente', 'Sin registro en control de entrada'),
                    (%s, %s, 'retardo', 'Retraso de 15 minutos reportado')
                RETURNING id, usuario_id, estado
                """,
                (
                    users["estudiante"], jornada_clase_id,
                    users["personal"], jornada_turno_id,
                    users["docente"], jornada_turno_id,
                ),
            )
            asistencias_rows = cur.fetchall()
            asistencia_ausente_id = next(r["id"] for r in asistencias_rows if r["estado"] == "ausente")
            asistencia_retardo_id = next(r["id"] for r in asistencias_rows if r["estado"] == "retardo")

            # 3. Justificativos: uno aprobado (actualiza asistencia a 'justificado') y otro pendiente
            cur.execute(
                """
                INSERT INTO justificativos (asistencia_id, motivo, soporte_url, estado)
                VALUES
                    (%s, 'Reposo médico ambulatorio emitido el mismo día.', 'https://intranet.gacri.edu.ve/soportes/just-001.pdf', 'pendiente'),
                    (%s, 'Falla de transporte público en avenida principal.', 'https://intranet.gacri.edu.ve/soportes/just-002.pdf', 'pendiente')
                RETURNING id
                """,
                (asistencia_ausente_id, asistencia_retardo_id),
            )
            justificativo_aprobable_id = cur.fetchall()[0]["id"]

            # Al aprobar: trg_validar_revision_justificativo + trg_sync_justificativo_estado + trg_auditoria_justificativos
            cur.execute(
                """
                UPDATE justificativos
                   SET estado = 'aprobado',
                       revisado_por = %s,
                       comentario_revision = 'Constancia médica verificada por coordinación.'
                 WHERE id = %s
                """,
                (users["administrador"], justificativo_aprobable_id),
            )

        # 4. Comunicados y Mensajería interna (ejercita trg_notificar_mensaje_nuevo)
        cur.execute("SELECT COUNT(*) AS total FROM comunicados")
        if cur.fetchone()["total"] == 0:
            cur.execute(
                """
                INSERT INTO comunicados (titulo, contenido, autor_id, prioridad, fecha_expiracion, activo)
                VALUES
                    ('Bienvenida al Sistema GACRI', 'El registro de asistencia e incidencias opera ahora sobre PostgreSQL.', %s, 'alta', CURRENT_TIMESTAMP + INTERVAL '30 days', TRUE),
                    ('Mantenimiento Eléctrico Preventivo', 'Se realizará revisión de tableros eléctricos este viernes de 14:00 a 16:00.', %s, 'urgente', CURRENT_TIMESTAMP + INTERVAL '7 days', TRUE)
                """,
                (users["coordinador"], users["administrador"]),
            )

        cur.execute("SELECT COUNT(*) AS total FROM mensajes")
        if cur.fetchone()["total"] == 0:
            cur.execute(
                """
                INSERT INTO mensajes (remitente_id, destinatario_id, asunto, mensaje)
                VALUES
                    (%s, %s, 'Planificación semanal de laboratorio', 'Por favor confirmar disponibilidad del Laboratorio 1 para el jueves.'),
                    (%s, %s, 'Revisión de justificativo', 'Tu constancia fue recibida y procesada correctamente.')
                """,
                (users["coordinador"], users["docente"], users["supervisor"], users["personal"]),
            )

        # 5. Incidencias (ejercita trg_validar_incidencia, trg_sync_incidencia_historial_notificacion y trg_auditoria_incidencias)
        cur.execute("SELECT COUNT(*) AS total FROM incidencias")
        if cur.fetchone()["total"] == 0:
            cur.execute(
                """
                INSERT INTO incidencias (
                    codigo_ticket, titulo, descripcion, ubicacion,
                    categoria_id, reportado_por, asignado_a, prioridad, estado
                )
                VALUES
                    ('INC-2026-0001', 'Cortocircuito en toma del Laboratorio 1', 'Chispazo al conectar el proyector multimedia.', 'Laboratorio 1 - Piso 2', %s, %s, %s, 'alta', 'abierta'),
                    ('INC-2026-0002', 'Sin conexión Wi-Fi en Coordinación', 'El punto de acceso perdió enlace con el switch principal.', 'Oficina de Coordinación', %s, %s, %s, 'critica', 'abierta'),
                    ('INC-2026-0003', 'Cerradura trabada en depósito', 'La puerta del depósito de materiales requiere reemplazo de cilindro.', 'Planta Baja - Ala Norte', %s, %s, NULL, 'media', 'abierta')
                RETURNING id, codigo_ticket
                """,
                (
                    cats["Servicios Básicos"], users["docente"], users["personal"],
                    cats["Redes"], users["coordinador"], users["supervisor"],
                    cats["Seguridad"], users["estudiante"],
                ),
            )
            inc_map = {row["codigo_ticket"]: row["id"] for row in cur.fetchall()}

            # Transición a en_proceso (registra historial + notificación + auditoría)
            cur.execute(
                "UPDATE incidencias SET estado = 'en_proceso' WHERE id = %s",
                (inc_map["INC-2026-0001"],),
            )

            # Transición a resuelta con comentario obligatorio (valida comentario + fija fecha_cierre + historial + notificación)
            cur.execute(
                """
                UPDATE incidencias
                   SET estado = 'resuelta',
                       comentario_resolucion = 'Se sustituyó el cable UTP dañado y se reinició el switch principal.'
                 WHERE id = %s
                """,
                (inc_map["INC-2026-0002"],),
            )

    conn.commit()


def init_db(dsn: str | None = None, *, with_seed: bool = True):
    """
    Inicializa el esquema completo en PostgreSQL (tablas, índices, funciones y triggers)
    y carga los datos semilla iniciales si with_seed=True.
    """
    conn = get_connection(dsn)
    try:
        with conn.cursor() as cur:
            cur.execute(SCHEMA_SQL)
        conn.commit()
        if with_seed:
            seed_initial_data(conn)
        return conn
    except Exception:
        conn.rollback()
        conn.close()
        raise


if __name__ == "__main__":
    config = get_db_config()
    target = config.get("dsn") or f"{config['user']}@{config['host']}:{config['port']}/{config['dbname']}"
    print(f"[*] Inicializando base de datos PostgreSQL en: {target}")
    connection = init_db()
    try:
        with connection.cursor() as cur:
            cur.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM information_schema.tables
                     WHERE table_schema = 'public' AND table_type = 'BASE TABLE') AS tablas,
                    (SELECT COUNT(*) FROM pg_indexes
                     WHERE schemaname = 'public') AS indices,
                    (SELECT COUNT(*) FROM pg_trigger t
                     JOIN pg_class c ON c.oid = t.tgrelid
                     JOIN pg_namespace n ON n.oid = c.relnamespace
                     WHERE n.nspname = 'public' AND NOT t.tgisinternal) AS triggers
                """
            )
            stats = cur.fetchone()
        print("[+] Esquema, índices y triggers creados exitosamente.")
        print(
            f"[+] Resumen: {stats['tablas']} tablas, "
            f"{stats['indices']} índices, {stats['triggers']} disparadores."
        )
    finally:
        connection.close()
