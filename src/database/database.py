"""
Módulo de Base de Datos - Colegio Luisa Cáceres de Arismendi (GACRI)
Gestión escolar local con SQLite, índices B-tree y disparadores (Triggers).
"""

import sqlite3
import os
import hashlib
from pathlib import Path

# Rutas estándar del proyecto
BASE_DIR = Path(__file__).resolve().parent.parent.parent
DATA_DIR = BASE_DIR / "data"
DEFAULT_DB_PATH = DATA_DIR / "gacri.db"


def hash_password(password: str) -> str:
    """Genera hash seguro PBKDF2 para contraseñas locales."""
    salt = b"gacri_salt_luisa_caceres_2026"
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 100000).hex()


def get_connection(db_path: Path | str = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """
    Retorna una conexión configurada con PRAGMA foreign_keys y WAL activo.
    """
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    return conn


SCHEMA_SQL = """
-- ============================================================================
-- 1. MÓDULO: USUARIOS Y ACCESO
-- ============================================================================
CREATE TABLE IF NOT EXISTS usuarios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL COLLATE NOCASE,
    password_hash TEXT NOT NULL,
    rol TEXT NOT NULL CHECK(rol IN ('COORDINADOR', 'ADMINISTRADOR', 'DOCENTE')),
    nombre_completo TEXT NOT NULL,
    activo INTEGER NOT NULL DEFAULT 1 CHECK(activo IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (DATETIME('now', 'localtime'))
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_idx_usuarios_username 
ON usuarios(username);

-- ============================================================================
-- 2. MÓDULO: DATOS ESCOLARES (DOCENTES, SECCIONES, ESTUDIANTES)
-- ============================================================================
CREATE TABLE IF NOT EXISTS docentes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    usuario_id INTEGER UNIQUE REFERENCES usuarios(id) ON DELETE SET NULL,
    cedula TEXT NOT NULL,
    nombres TEXT NOT NULL,
    apellidos TEXT NOT NULL,
    telefono TEXT,
    email TEXT,
    especialidad TEXT,
    activo INTEGER NOT NULL DEFAULT 1 CHECK(activo IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (DATETIME('now', 'localtime'))
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_idx_docentes_cedula 
ON docentes(cedula);

CREATE INDEX IF NOT EXISTS idx_docentes_activo_apellidos 
ON docentes(activo, apellidos, nombres);

CREATE TABLE IF NOT EXISTS secciones (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    grado_ano TEXT NOT NULL,
    seccion TEXT NOT NULL,
    periodo_academico TEXT NOT NULL,
    docente_guia_id INTEGER REFERENCES docentes(id) ON DELETE SET NULL,
    activo INTEGER NOT NULL DEFAULT 1 CHECK(activo IN (0, 1))
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_idx_secciones_clave 
ON secciones(grado_ano, seccion, periodo_academico);

CREATE INDEX IF NOT EXISTS idx_secciones_periodo_activo 
ON secciones(periodo_academico, activo);

CREATE TABLE IF NOT EXISTS estudiantes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cedula_escolar TEXT NOT NULL,
    nombres TEXT NOT NULL,
    apellidos TEXT NOT NULL,
    fecha_nacimiento TEXT,
    genero TEXT CHECK(genero IN ('M', 'F')),
    seccion_id INTEGER NOT NULL REFERENCES secciones(id) ON DELETE RESTRICT,
    representante_nombre TEXT NOT NULL,
    representante_telefono TEXT NOT NULL,
    representante_cedula TEXT,
    activo INTEGER NOT NULL DEFAULT 1 CHECK(activo IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT (DATETIME('now', 'localtime'))
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_idx_estudiantes_cedula 
ON estudiantes(cedula_escolar);

-- Índice compuesto para listados rápidos por sección y ordenamiento alfabético
CREATE INDEX IF NOT EXISTS idx_estudiantes_seccion_activo_apellidos 
ON estudiantes(seccion_id, activo, apellidos, nombres);

-- ============================================================================
-- 3. MÓDULO: ASISTENCIA
-- ============================================================================
CREATE TABLE IF NOT EXISTS asistencias (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    seccion_id INTEGER NOT NULL REFERENCES secciones(id) ON DELETE RESTRICT,
    fecha TEXT NOT NULL, -- Formato ISO: YYYY-MM-DD
    registrado_por INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE RESTRICT,
    observaciones TEXT,
    created_at TEXT NOT NULL DEFAULT (DATETIME('now', 'localtime'))
);

-- Solo una lista de asistencia por sección en un día
CREATE UNIQUE INDEX IF NOT EXISTS uq_idx_asistencias_seccion_fecha 
ON asistencias(seccion_id, fecha);

CREATE INDEX IF NOT EXISTS idx_asistencias_fecha_seccion 
ON asistencias(fecha DESC, seccion_id);

CREATE TABLE IF NOT EXISTS asistencia_detalles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    asistencia_id INTEGER NOT NULL REFERENCES asistencias(id) ON DELETE CASCADE,
    estudiante_id INTEGER NOT NULL REFERENCES estudiantes(id) ON DELETE RESTRICT,
    estado TEXT NOT NULL CHECK(estado IN ('PRESENTE', 'AUSENTE', 'JUSTIFICADO', 'RETARDO')),
    observacion TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_idx_asistencia_detalles_unica 
ON asistencia_detalles(asistencia_id, estudiante_id);

CREATE INDEX IF NOT EXISTS idx_asistencia_detalles_estado 
ON asistencia_detalles(asistencia_id, estado);

CREATE INDEX IF NOT EXISTS idx_asistencia_detalles_estudiante 
ON asistencia_detalles(estudiante_id, estado);

-- ============================================================================
-- 4. MÓDULO: COMUNICACIÓN (HORARIOS, ACTIVIDADES, AVISOS + WHATSAPP)
-- ============================================================================
CREATE TABLE IF NOT EXISTS comunicaciones (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tipo TEXT NOT NULL CHECK(tipo IN ('HORARIO', 'ACTIVIDAD', 'AVISO')),
    titulo TEXT NOT NULL,
    contenido TEXT NOT NULL,
    texto_whatsapp TEXT NOT NULL,
    seccion_id INTEGER REFERENCES secciones(id) ON DELETE CASCADE, -- NULL = Aviso general institucional
    created_by INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE RESTRICT,
    fecha_evento TEXT,
    fecha_publicacion TEXT NOT NULL DEFAULT (DATETIME('now', 'localtime'))
);

CREATE INDEX IF NOT EXISTS idx_comunicaciones_tipo_fecha 
ON comunicaciones(tipo, fecha_publicacion DESC);

CREATE INDEX IF NOT EXISTS idx_comunicaciones_seccion 
ON comunicaciones(seccion_id, fecha_publicacion DESC);

-- ============================================================================
-- 5. MÓDULO: INCIDENCIAS
-- ============================================================================
CREATE TABLE IF NOT EXISTS categorias_incidencias (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    nombre TEXT NOT NULL COLLATE NOCASE,
    descripcion TEXT,
    activo INTEGER NOT NULL DEFAULT 1 CHECK(activo IN (0, 1))
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_idx_categorias_nombre 
ON categorias_incidencias(nombre);

CREATE TABLE IF NOT EXISTS incidencias (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo TEXT NOT NULL,
    titulo TEXT NOT NULL,
    descripcion TEXT NOT NULL,
    ubicacion TEXT NOT NULL,
    categoria_id INTEGER REFERENCES categorias_incidencias(id) ON DELETE RESTRICT,
    categoria_sugerida_ia_id INTEGER REFERENCES categorias_incidencias(id) ON DELETE SET NULL,
    ia_confianza REAL,
    confirmada_ia INTEGER NOT NULL DEFAULT 0 CHECK(confirmada_ia IN (0, 1)),
    estado TEXT NOT NULL DEFAULT 'REPORTADA' CHECK(estado IN ('REPORTADA', 'EN_PROCESO', 'RESUELTA', 'DESCARTADA')),
    prioridad TEXT NOT NULL DEFAULT 'MEDIA' CHECK(prioridad IN ('BAJA', 'MEDIA', 'ALTA', 'URGENTE')),
    reportado_por INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE RESTRICT,
    fecha_reporte TEXT NOT NULL DEFAULT (DATETIME('now', 'localtime')),
    resuelta_en TEXT,
    notas_resolucion TEXT
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_idx_incidencias_codigo 
ON incidencias(codigo);

CREATE INDEX IF NOT EXISTS idx_incidencias_estado_fecha 
ON incidencias(estado, fecha_reporte DESC);

CREATE INDEX IF NOT EXISTS idx_incidencias_categoria_estado 
ON incidencias(categoria_id, estado);

CREATE INDEX IF NOT EXISTS idx_incidencias_prioridad 
ON incidencias(prioridad, estado);

-- ============================================================================
-- 6. MÓDULO: IA INCIDENCIAS & AUDITORÍA
-- ============================================================================
CREATE TABLE IF NOT EXISTS auditoria_incidencias (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    incidencia_id INTEGER NOT NULL REFERENCES incidencias(id) ON DELETE CASCADE,
    estado_anterior TEXT NOT NULL,
    estado_nuevo TEXT NOT NULL,
    usuario_id INTEGER REFERENCES usuarios(id) ON DELETE SET NULL,
    fecha TEXT NOT NULL DEFAULT (DATETIME('now', 'localtime')),
    observacion TEXT
);

CREATE INDEX IF NOT EXISTS idx_auditoria_incidencias_rel 
ON auditoria_incidencias(incidencia_id, fecha DESC);

CREATE TABLE IF NOT EXISTS incidencias_dataset_ml (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    incidencia_id INTEGER REFERENCES incidencias(id) ON DELETE SET NULL,
    texto_incidencia TEXT NOT NULL,
    categoria_id INTEGER NOT NULL REFERENCES categorias_incidencias(id) ON DELETE RESTRICT,
    es_evaluacion INTEGER NOT NULL DEFAULT 0 CHECK(es_evaluacion IN (0, 1)), -- 0=Train, 1=Eval/Test
    origen TEXT NOT NULL CHECK(origen IN ('SEED_INICIAL', 'CONFIRMACION_HUMANA', 'CORRECCION_HUMANA')),
    created_at TEXT NOT NULL DEFAULT (DATETIME('now', 'localtime'))
);

CREATE INDEX IF NOT EXISTS idx_dataset_ml_entrenamiento 
ON incidencias_dataset_ml(es_evaluacion, categoria_id);

-- ============================================================================
-- DISPARADORES (TRIGGERS): AUDITORÍA, VALIDACIÓN Y SINCRONIZACIÓN
-- ============================================================================

-- [AUDITORÍA 1]: Historial automático al cambiar de estado una incidencia
CREATE TRIGGER IF NOT EXISTS trg_auditoria_incidencia_cambio_estado
AFTER UPDATE OF estado ON incidencias
FOR EACH ROW
WHEN OLD.estado != NEW.estado
BEGIN
    INSERT INTO auditoria_incidencias (
        incidencia_id,
        estado_anterior,
        estado_nuevo,
        usuario_id,
        fecha,
        observacion
    ) VALUES (
        NEW.id,
        OLD.estado,
        NEW.estado,
        NEW.reportado_por,
        DATETIME('now', 'localtime'),
        CASE 
            WHEN NEW.estado = 'RESUELTA' THEN 'Resolución registrada: ' || COALESCE(NEW.notas_resolucion, 'Sin notas')
            WHEN NEW.estado = 'DESCARTADA' THEN 'Incidencia descartada'
            ELSE 'Transición de estado a ' || NEW.estado
        END
    );
END;

-- [VALIDACIÓN 1]: Bloquear registro de asistencia con fecha futura (INSERT)
CREATE TRIGGER IF NOT EXISTS trg_valida_asistencia_fecha_futura_ins
BEFORE INSERT ON asistencias
FOR EACH ROW
WHEN NEW.fecha > DATE('now', 'localtime')
BEGIN
    SELECT RAISE(ABORT, 'Validación BD: No se permite registrar asistencia con fecha futura.');
END;

-- [VALIDACIÓN 2]: Bloquear actualización de asistencia con fecha futura (UPDATE)
CREATE TRIGGER IF NOT EXISTS trg_valida_asistencia_fecha_futura_upd
BEFORE UPDATE OF fecha ON asistencias
FOR EACH ROW
WHEN NEW.fecha > DATE('now', 'localtime')
BEGIN
    SELECT RAISE(ABORT, 'Validación BD: No se permite registrar asistencia con fecha futura.');
END;

-- [VALIDACIÓN 3]: Estudiante debe pertenecer obligatoriamente a la sección de la asistencia
CREATE TRIGGER IF NOT EXISTS trg_valida_estudiante_seccion_asistencia
BEFORE INSERT ON asistencia_detalles
FOR EACH ROW
WHEN (SELECT seccion_id FROM estudiantes WHERE id = NEW.estudiante_id) != 
     (SELECT seccion_id FROM asistencias WHERE id = NEW.asistencia_id)
BEGIN
    SELECT RAISE(ABORT, 'Validación BD: El estudiante no pertenece a la sección evaluada en esta asistencia.');
END;

-- [VALIDACIÓN 4]: Bloquear modificación o reapertura de una incidencia DESCARTADA
CREATE TRIGGER IF NOT EXISTS trg_valida_incidencia_descartada_bloqueo
BEFORE UPDATE ON incidencias
FOR EACH ROW
WHEN OLD.estado = 'DESCARTADA' AND NEW.estado != 'DESCARTADA'
BEGIN
    SELECT RAISE(ABORT, 'Validación BD: Una incidencia DESCARTADA es de cierre definitivo y no puede reabrirse.');
END;

-- [VALIDACIÓN 5]: Una incidencia marcada como RESUELTA exige notas de resolución
CREATE TRIGGER IF NOT EXISTS trg_valida_incidencia_resuelta_notas
BEFORE UPDATE OF estado ON incidencias
FOR EACH ROW
WHEN NEW.estado = 'RESUELTA' AND (NEW.notas_resolucion IS NULL OR LENGTH(TRIM(NEW.notas_resolucion)) = 0)
BEGIN
    SELECT RAISE(ABORT, 'Validación BD: Marcar una incidencia como RESUELTA requiere especificar notas de resolución.');
END;

-- [SINCRONIZACIÓN 1]: Fijar timestamp de resolución al pasar a RESUELTA
CREATE TRIGGER IF NOT EXISTS trg_sync_incidencia_resuelta_timestamp
AFTER UPDATE OF estado ON incidencias
FOR EACH ROW
WHEN NEW.estado = 'RESUELTA' AND NEW.resuelta_en IS NULL
BEGIN
    UPDATE incidencias
    SET resuelta_en = DATETIME('now', 'localtime')
    WHERE id = NEW.id;
END;

-- [SINCRONIZACIÓN 2]: Al confirmar o corregir sugerencia de IA, alimentar dataset de reentrenamiento
CREATE TRIGGER IF NOT EXISTS trg_sync_incidencia_confirmada_a_dataset_ml
AFTER UPDATE OF confirmada_ia, categoria_id ON incidencias
FOR EACH ROW
WHEN NEW.confirmada_ia = 1 AND OLD.confirmada_ia = 0 AND NEW.categoria_id IS NOT NULL
BEGIN
    INSERT INTO incidencias_dataset_ml (
        incidencia_id,
        texto_incidencia,
        categoria_id,
        es_evaluacion,
        origen,
        created_at
    ) VALUES (
        NEW.id,
        NEW.titulo || '. ' || NEW.descripcion || '. Ubicación: ' || NEW.ubicacion,
        NEW.categoria_id,
        0,
        CASE 
            WHEN NEW.categoria_sugerida_ia_id = NEW.categoria_id THEN 'CONFIRMACION_HUMANA'
            ELSE 'CORRECCION_HUMANA'
        END,
        DATETIME('now', 'localtime')
    );
END;
"""


def seed_initial_data(conn: sqlite3.Connection):
    """Inserta datos semilla esenciales si la base de datos está vacía."""
    cursor = conn.cursor()

    # 1. Categorías iniciales de incidencias
    categorias = [
        ("Electricidad", "Fallas eléctricas, cableado, interruptores, bombillos, tableros y cortocircuitos."),
        ("Agua y plomería", "Tuberías rotas, filtraciones, baños inoperativos, falta de agua y bombas."),
        ("Mobiliario", "Pupitres dañados, escritorios, estanterías, pizarras y sillas rotas."),
        ("Infraestructura física", "Paredes agrietadas, techos con filtración, pisos dañados, ventanas y rejas."),
        ("Tecnología y redes", "Fallas en equipos de computación, cableado de red, proyectores o impresoras.")
    ]
    cursor.executemany("""
        INSERT OR IGNORE INTO categorias_incidencias (nombre, descripcion)
        VALUES (?, ?)
    """, categorias)

    # 2. Usuario administrador inicial por defecto (admin / admin123)
    cursor.execute("SELECT COUNT(*) FROM usuarios")
    if cursor.fetchone()[0] == 0:
        cursor.execute("""
            INSERT INTO usuarios (username, password_hash, rol, nombre_completo, activo)
            VALUES (?, ?, ?, ?, 1)
        """, (
            "admin",
            hash_password("admin123"),
            "COORDINADOR",
            "Coordinación General - Luisa Cáceres de Arismendi"
        ))

    # 3. Datos iniciales curados para el clasificador supervisado (Train y Test)
    cursor.execute("SELECT COUNT(*) FROM incidencias_dataset_ml")
    if cursor.fetchone()[0] == 0:
        # Obtener mapeo de categorias
        cursor.execute("SELECT id, nombre FROM categorias_incidencias")
        cat_map = {row["nombre"]: row["id"] for row in cursor.fetchall()}

        dataset_semilla = [
            # Electricidad
            ("Cortocircuito en el enchufe del laboratorio de computación", cat_map["Electricidad"], 0),
            ("Bombillo quemado y cables expuestos en pasillo planta alta", cat_map["Electricidad"], 0),
            ("Breaker de la sala de profesores se salta continuamente", cat_map["Electricidad"], 0),
            ("Falla de corriente en enchufes del salón 4B", cat_map["Electricidad"], 1),
            ("Lámpara fluorescente parpadea y huele a quemado", cat_map["Electricidad"], 1),

            # Agua y plomería
            ("Tubería de agua rota con bote constante en el baño de niñas", cat_map["Agua y plomería"], 0),
            ("Lavamanos desbordado y drenaje obstruido en piso 1", cat_map["Agua y plomería"], 0),
            ("Bomba de agua hace ruido extraño y no sube agua a los tanques", cat_map["Agua y plomería"], 0),
            ("Fuga de agua potable bajo el lavaplatos de la cantina", cat_map["Agua y plomería"], 1),
            ("Inodoro trancado en el baño de docentes", cat_map["Agua y plomería"], 1),

            # Mobiliario
            ("Cinco pupitres con tablones partidos y tornillos salidos", cat_map["Mobiliario"], 0),
            ("Pizarra acrílica desprendida de la pared en el aula 2A", cat_map["Mobiliario"], 0),
            ("Silla de oficina del coordinador tiene la base rota", cat_map["Mobiliario"], 0),
            ("Escritorio de docente inestable y gaveta trabada", cat_map["Mobiliario"], 1),
            ("Estantería de la biblioteca a punto de caerse por pata rota", cat_map["Mobiliario"], 1),

            # Infraestructura física
            ("Grieta pronunciada en la pared del salón 3C", cat_map["Infraestructura física"], 0),
            ("Filtración de lluvia por el techo del auditorio escolar", cat_map["Infraestructura física"], 0),
            ("Cerradura rota y puerta trabada en la entrada principal", cat_map["Infraestructura física"], 0),
            ("Hueco en el piso de la cancha deportiva genera tropiezos", cat_map["Infraestructura física"], 1),
            ("Vidrio de ventana roto en planta baja tras pelotazo", cat_map["Infraestructura física"], 1),

            # Tecnología y redes
            ("Computadora no enciende en dirección administrativa", cat_map["Tecnología y redes"], 0),
            ("Cable de red roto sin conexión a internet en coordinación", cat_map["Tecnología y redes"], 0),
            ("Proyector multimedia no reconoce la señal de video", cat_map["Tecnología y redes"], 0),
            ("Impresora de secretaría atascada y no toma las hojas", cat_map["Tecnología y redes"], 1),
            ("Monitor parpadea y muestra líneas horizontales", cat_map["Tecnología y redes"], 1),
        ]

        cursor.executemany("""
            INSERT INTO incidencias_dataset_ml (texto_incidencia, categoria_id, es_evaluacion, origen)
            VALUES (?, ?, ?, 'SEED_INICIAL')
        """, dataset_semilla)

    conn.commit()


def init_db(db_path: Path | str = DEFAULT_DB_PATH) -> sqlite3.Connection:
    """Inicializa el esquema completo de la base de datos y datos semilla."""
    conn = get_connection(db_path)
    with conn:
        conn.executescript(SCHEMA_SQL)
        seed_initial_data(conn)
    return conn


if __name__ == "__main__":
    print(f"[*] Inicializando base de datos en: {DEFAULT_DB_PATH}")
    connection = init_db()
    print("[+] Tablas, índices y triggers creados exitosamente.")
    
    # Verificación rápida de tablas creadas
    cur = connection.cursor()
    cur.execute("SELECT name, type FROM sqlite_master WHERE type IN ('table', 'index', 'trigger') ORDER BY type, name")
    items = cur.fetchall()
    
    counts = {"table": 0, "index": 0, "trigger": 0}
    for item in items:
        if not item["name"].startswith("sqlite_"):
            counts[item["type"]] += 1
            
    print(f"[+] Resumen: {counts['table']} tablas, {counts['index']} índices, {counts['trigger']} disparadores.")
    connection.close()
