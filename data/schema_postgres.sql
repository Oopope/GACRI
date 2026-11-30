-- ============================================================================
-- PROYECTO GACRI - Sistema de Gestión de Asistencia, Comunicación y Reporte de Incidencias
-- Base de Datos: PostgreSQL (12+)
-- Archivo: data/schema_postgres.sql
-- Descripción: Esquema relacional completo con restricciones de integridad,
--              índices B-Tree (simples, compuestos, funcionales y parciales)
--              y disparadores (Triggers PL/pgSQL) de auditoría, validación
--              dinámica y sincronización automática.
-- ============================================================================

-- ============================================================================
-- MÓDULO 1: USUARIOS Y ROLES
-- ============================================================================

-- Tabla central de usuarios del sistema (administradores, coordinadores,
-- docentes, supervisores, estudiantes y personal).
CREATE TABLE IF NOT EXISTS usuarios (
    id              SERIAL PRIMARY KEY,
    cedula          VARCHAR(20) NOT NULL,
    nombres         VARCHAR(100) NOT NULL,
    apellidos       VARCHAR(100) NOT NULL,
    correo          VARCHAR(150) NOT NULL,
    password_hash   VARCHAR(255) NOT NULL,
    rol             VARCHAR(30) NOT NULL
                    CHECK (rol IN ('administrador', 'coordinador', 'docente', 'supervisor', 'estudiante', 'personal')),
    activo          BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- [ÍNDICE UNIQUE B-Tree] Garantiza cédula única y acelera búsquedas exactas en login/perfil (evita Seq Scan).
CREATE UNIQUE INDEX IF NOT EXISTS uq_idx_usuarios_cedula
    ON usuarios (cedula);

-- [ÍNDICE UNIQUE Funcional B-Tree] Garantiza unicidad del correo sin distinguir mayúsculas/minúsculas
-- y optimiza consultas de autenticación: WHERE LOWER(correo) = LOWER($1).
CREATE UNIQUE INDEX IF NOT EXISTS uq_idx_usuarios_correo
    ON usuarios (LOWER(correo));

-- [ÍNDICE Compuesto B-Tree] Optimiza listados filtrados por rol y estado activo:
-- Ej.: SELECT * FROM usuarios WHERE rol = 'docente' AND activo = TRUE.
CREATE INDEX IF NOT EXISTS idx_usuarios_rol_activo
    ON usuarios (rol, activo);

-- [ÍNDICE Compuesto B-Tree] Optimiza directorios y ordenamiento alfabético por apellidos y nombres.
CREATE INDEX IF NOT EXISTS idx_usuarios_apellidos_nombres
    ON usuarios (apellidos, nombres);


-- ============================================================================
-- MÓDULO 2: GESTIÓN DE ASISTENCIA
-- ============================================================================

-- Registro de jornadas, clases o turnos programados.
CREATE TABLE IF NOT EXISTS jornadas (
    id              SERIAL PRIMARY KEY,
    nombre          VARCHAR(120) NOT NULL,
    tipo            VARCHAR(30) NOT NULL DEFAULT 'clase'
                    CHECK (tipo IN ('clase', 'jornada', 'turno', 'evento')),
    fecha           DATE NOT NULL,
    hora_inicio     TIME NOT NULL,
    hora_fin        TIME NOT NULL,
    ubicacion       VARCHAR(120) NOT NULL,
    responsable_id  INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE RESTRICT,
    estado          VARCHAR(20) NOT NULL DEFAULT 'programada'
                    CHECK (estado IN ('programada', 'en_curso', 'cerrada', 'cancelada')),
    activa          BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- [ÍNDICE Compuesto B-Tree] Optimiza filtros por rango de fechas y orden cronológico de horarios:
-- Ej.: SELECT * FROM jornadas WHERE fecha BETWEEN $1 AND $2 ORDER BY fecha DESC, hora_inicio.
CREATE INDEX IF NOT EXISTS idx_jornadas_fecha_horario
    ON jornadas (fecha DESC, hora_inicio);

-- [ÍNDICE Compuesto B-Tree sobre FK] Evita Sequential Scan al consultar jornadas asignadas a un responsable.
CREATE INDEX IF NOT EXISTS idx_jornadas_responsable_fecha
    ON jornadas (responsable_id, fecha DESC);


-- Registro individual de asistencia por usuario en cada jornada.
CREATE TABLE IF NOT EXISTS asistencias (
    id              SERIAL PRIMARY KEY,
    usuario_id      INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE RESTRICT,
    jornada_id      INTEGER NOT NULL REFERENCES jornadas(id) ON DELETE CASCADE,
    estado          VARCHAR(20) NOT NULL
                    CHECK (estado IN ('presente', 'ausente', 'retardo', 'justificado')),
    hora_registro   TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    observaciones   TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- [ÍNDICE UNIQUE Compuesto B-Tree] Impide duplicar la asistencia de un mismo usuario en la misma jornada
-- y acelera búsquedas por jornada_id y por (jornada_id, usuario_id).
CREATE UNIQUE INDEX IF NOT EXISTS uq_idx_asistencias_jornada_usuario
    ON asistencias (jornada_id, usuario_id);

-- [ÍNDICE Compuesto B-Tree] Optimiza el historial de asistencia de un usuario y filtros por rango de hora_registro:
-- Ej.: SELECT * FROM asistencias WHERE usuario_id = $1 AND hora_registro BETWEEN $2 AND $3.
CREATE INDEX IF NOT EXISTS idx_asistencias_usuario_hora
    ON asistencias (usuario_id, hora_registro DESC);

-- [ÍNDICE Compuesto B-Tree] Acelera reportes estadísticos de presentes/ausentes/retardos dentro de una jornada.
CREATE INDEX IF NOT EXISTS idx_asistencias_jornada_estado
    ON asistencias (jornada_id, estado);


-- Justificativos de inasistencia o retardo asociados a un registro de asistencia.
CREATE TABLE IF NOT EXISTS justificativos (
    id                  SERIAL PRIMARY KEY,
    asistencia_id       INTEGER NOT NULL REFERENCES asistencias(id) ON DELETE CASCADE,
    motivo              TEXT NOT NULL,
    soporte_url         VARCHAR(500),
    estado              VARCHAR(20) NOT NULL DEFAULT 'pendiente'
                        CHECK (estado IN ('pendiente', 'aprobado', 'rechazado')),
    revisado_por        INTEGER REFERENCES usuarios(id) ON DELETE SET NULL,
    comentario_revision TEXT,
    fecha_solicitud     TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    fecha_revision      TIMESTAMPTZ,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- [ÍNDICE B-Tree sobre FK] Acelera los JOIN entre asistencias y justificativos.
CREATE INDEX IF NOT EXISTS idx_justificativos_asistencia
    ON justificativos (asistencia_id);

-- [ÍNDICE Parcial B-Tree] Indexa únicamente los justificativos pendientes de revisión,
-- manteniendo el índice compacto y ultrarrápido para la bandeja de aprobación.
CREATE INDEX IF NOT EXISTS idx_justificativos_pendientes
    ON justificativos (fecha_solicitud DESC)
    WHERE estado = 'pendiente';


-- ============================================================================
-- MÓDULO 3: COMUNICACIÓN
-- ============================================================================

-- Anuncios o comunicados institucionales.
CREATE TABLE IF NOT EXISTS comunicados (
    id                  SERIAL PRIMARY KEY,
    titulo              VARCHAR(200) NOT NULL,
    contenido           TEXT NOT NULL,
    autor_id            INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE RESTRICT,
    prioridad           VARCHAR(20) NOT NULL DEFAULT 'normal'
                        CHECK (prioridad IN ('baja', 'normal', 'alta', 'urgente')),
    fecha_publicacion   TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    fecha_expiracion    TIMESTAMPTZ,
    activo              BOOLEAN NOT NULL DEFAULT TRUE,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_comunicados_expiracion
        CHECK (fecha_expiracion IS NULL OR fecha_expiracion > fecha_publicacion)
);

-- [ÍNDICE Parcial Compuesto B-Tree] Optimiza el tablero principal de comunicados vigentes ordenados por prioridad y fecha.
CREATE INDEX IF NOT EXISTS idx_comunicados_activos_publicacion
    ON comunicados (prioridad, fecha_publicacion DESC)
    WHERE activo = TRUE;

-- [ÍNDICE Compuesto B-Tree sobre FK] Acelera consultas de comunicados emitidos por un autor.
CREATE INDEX IF NOT EXISTS idx_comunicados_autor_fecha
    ON comunicados (autor_id, fecha_publicacion DESC);


-- Mensajería interna directa entre usuarios.
CREATE TABLE IF NOT EXISTS mensajes (
    id              SERIAL PRIMARY KEY,
    remitente_id    INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE RESTRICT,
    destinatario_id INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE RESTRICT,
    asunto          VARCHAR(200) NOT NULL,
    mensaje         TEXT NOT NULL,
    fecha_envio     TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    leido           BOOLEAN NOT NULL DEFAULT FALSE,
    fecha_lectura   TIMESTAMPTZ,
    CONSTRAINT chk_mensajes_distintos
        CHECK (remitente_id <> destinatario_id)
);

-- [ÍNDICE Compuesto B-Tree] Optimiza la bandeja de entrada por destinatario y estado de lectura:
-- Ej.: SELECT * FROM mensajes WHERE destinatario_id = $1 AND leido = FALSE ORDER BY fecha_envio DESC.
CREATE INDEX IF NOT EXISTS idx_mensajes_destinatario_leido
    ON mensajes (destinatario_id, leido, fecha_envio DESC);

-- [ÍNDICE Compuesto B-Tree sobre FK] Optimiza la bandeja de mensajes enviados por remitente.
CREATE INDEX IF NOT EXISTS idx_mensajes_remitente_fecha
    ON mensajes (remitente_id, fecha_envio DESC);


-- Notificaciones automáticas del sistema (asistencia, mensajes, incidencias, comunicados).
CREATE TABLE IF NOT EXISTS notificaciones (
    id                  SERIAL PRIMARY KEY,
    usuario_id          INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE CASCADE,
    tipo                VARCHAR(30) NOT NULL
                        CHECK (tipo IN ('asistencia', 'mensaje', 'incidencia', 'comunicado', 'sistema')),
    titulo              VARCHAR(200) NOT NULL,
    mensaje             TEXT NOT NULL,
    referencia_tabla    VARCHAR(60),
    referencia_id       INTEGER,
    leido               BOOLEAN NOT NULL DEFAULT FALSE,
    fecha_creacion      TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- [ÍNDICE Compuesto B-Tree] Acelera la consulta general de notificaciones por usuario y estado leído/no leído.
CREATE INDEX IF NOT EXISTS idx_notificaciones_usuario_leido
    ON notificaciones (usuario_id, leido, fecha_creacion DESC);

-- [ÍNDICE Parcial B-Tree] Optimiza específicamente el conteo y listado de notificaciones no leídas:
-- Ej.: SELECT COUNT(*) FROM notificaciones WHERE usuario_id = $1 AND leido = FALSE.
CREATE INDEX IF NOT EXISTS idx_notificaciones_no_leidas_parcial
    ON notificaciones (usuario_id, fecha_creacion DESC)
    WHERE leido = FALSE;


-- ============================================================================
-- MÓDULO 4: REPORTE DE INCIDENCIAS
-- ============================================================================

-- Catálogo de categorías de incidencias.
CREATE TABLE IF NOT EXISTS categorias_incidencias (
    id          SERIAL PRIMARY KEY,
    nombre      VARCHAR(100) NOT NULL,
    descripcion TEXT,
    activo      BOOLEAN NOT NULL DEFAULT TRUE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- [ÍNDICE UNIQUE Funcional B-Tree] Impide categorías duplicadas sin importar mayúsculas/minúsculas.
CREATE UNIQUE INDEX IF NOT EXISTS uq_idx_categorias_incidencias_nombre
    ON categorias_incidencias (LOWER(nombre));


-- Reportes de incidencias técnicas, de infraestructura o seguridad.
CREATE TABLE IF NOT EXISTS incidencias (
    id                      SERIAL PRIMARY KEY,
    codigo_ticket           VARCHAR(30) NOT NULL,
    titulo                  VARCHAR(200) NOT NULL,
    descripcion             TEXT NOT NULL,
    ubicacion               VARCHAR(200) NOT NULL,
    categoria_id            INTEGER NOT NULL REFERENCES categorias_incidencias(id) ON DELETE RESTRICT,
    reportado_por           INTEGER NOT NULL REFERENCES usuarios(id) ON DELETE RESTRICT,
    asignado_a              INTEGER REFERENCES usuarios(id) ON DELETE SET NULL,
    prioridad               VARCHAR(20) NOT NULL DEFAULT 'media'
                            CHECK (prioridad IN ('baja', 'media', 'alta', 'critica')),
    estado                  VARCHAR(20) NOT NULL DEFAULT 'abierta'
                            CHECK (estado IN ('abierta', 'en_proceso', 'resuelta', 'cerrada')),
    comentario_resolucion   TEXT,
    fecha_reporte           TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    fecha_cierre            TIMESTAMPTZ,
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- [ÍNDICE UNIQUE B-Tree] Garantiza unicidad del código de ticket y acelera búsqueda directa por ticket.
CREATE UNIQUE INDEX IF NOT EXISTS uq_idx_incidencias_codigo_ticket
    ON incidencias (codigo_ticket);

-- [ÍNDICE Compuesto B-Tree] Optimiza filtros por estado y rangos de fecha_reporte.
CREATE INDEX IF NOT EXISTS idx_incidencias_estado_fecha
    ON incidencias (estado, fecha_reporte DESC);

-- [ÍNDICE Compuesto B-Tree] Optimiza tableros operativos filtrados por prioridad y estado.
CREATE INDEX IF NOT EXISTS idx_incidencias_prioridad_estado
    ON incidencias (prioridad, estado);

-- [ÍNDICE Compuesto B-Tree sobre FK] Optimiza reportes analíticos por categoría y rango de fechas.
CREATE INDEX IF NOT EXISTS idx_incidencias_categoria_fecha
    ON incidencias (categoria_id, fecha_reporte DESC);

-- [ÍNDICE Parcial B-Tree] Optimiza la cola de trabajo excluyendo tickets ya cerrados (menor tamaño y mayor velocidad).
CREATE INDEX IF NOT EXISTS idx_incidencias_activas_parcial
    ON incidencias (prioridad, fecha_reporte DESC)
    WHERE estado <> 'cerrada';

-- [ÍNDICE Compuesto B-Tree sobre FK] Acelera la consulta "Mis incidencias reportadas".
CREATE INDEX IF NOT EXISTS idx_incidencias_reportado_por
    ON incidencias (reportado_por, fecha_reporte DESC);

-- [ÍNDICE Parcial B-Tree sobre FK] Acelera la consulta de incidencias asignadas a un técnico/responsable.
CREATE INDEX IF NOT EXISTS idx_incidencias_asignado_a
    ON incidencias (asignado_a, estado)
    WHERE asignado_a IS NOT NULL;


-- Bitácora de seguimiento y transiciones de estado de cada incidencia.
CREATE TABLE IF NOT EXISTS historial_incidencias (
    id                  SERIAL PRIMARY KEY,
    incidencia_id       INTEGER NOT NULL REFERENCES incidencias(id) ON DELETE CASCADE,
    usuario_id          INTEGER REFERENCES usuarios(id) ON DELETE SET NULL,
    comentario          TEXT NOT NULL,
    estado_anterior     VARCHAR(20),
    estado_nuevo        VARCHAR(20) NOT NULL
                        CHECK (estado_nuevo IN ('abierta', 'en_proceso', 'resuelta', 'cerrada')),
    fecha_actualizacion TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- [ÍNDICE Compuesto B-Tree sobre FK] Optimiza la línea de tiempo (timeline) de una incidencia.
CREATE INDEX IF NOT EXISTS idx_historial_incidencia_fecha
    ON historial_incidencias (incidencia_id, fecha_actualizacion DESC);


-- ============================================================================
-- MÓDULO TRANSVERSAL: AUDITORÍA DEL SISTEMA
-- ============================================================================

-- Bitácora forense genérica que almacena snapshots JSONB antes/después de cada cambio.
CREATE TABLE IF NOT EXISTS auditoria_sistema (
    id                  BIGSERIAL PRIMARY KEY,
    tabla_nombre        VARCHAR(80) NOT NULL,
    operacion           VARCHAR(10) NOT NULL CHECK (operacion IN ('INSERT', 'UPDATE', 'DELETE')),
    registro_id         INTEGER NOT NULL,
    datos_anteriores    JSONB,
    datos_nuevos        JSONB,
    usuario_bd          VARCHAR(100) NOT NULL DEFAULT CURRENT_USER,
    fecha_evento        TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- [ÍNDICE Compuesto B-Tree] Optimiza reconstruir la historia de un registro específico en cualquier tabla auditada.
CREATE INDEX IF NOT EXISTS idx_auditoria_tabla_registro
    ON auditoria_sistema (tabla_nombre, registro_id, fecha_evento DESC);

-- [ÍNDICE B-Tree] Optimiza consultas de auditoría por rango cronológico (ej. últimos 7 días).
CREATE INDEX IF NOT EXISTS idx_auditoria_fecha
    ON auditoria_sistema (fecha_evento DESC);


-- ============================================================================
-- FUNCIONES PL/pgSQL Y DISPARADORES (TRIGGERS)
-- ============================================================================

-- ----------------------------------------------------------------------------
-- CASO DE USO 1 (SINCRONIZACIÓN): Actualización automática de updated_at
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_actualizar_updated_at()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.updated_at := CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_usuarios_updated_at ON usuarios;
CREATE TRIGGER trg_usuarios_updated_at
    BEFORE UPDATE ON usuarios
    FOR EACH ROW
    EXECUTE FUNCTION fn_actualizar_updated_at();

DROP TRIGGER IF EXISTS trg_jornadas_updated_at ON jornadas;
CREATE TRIGGER trg_jornadas_updated_at
    BEFORE UPDATE ON jornadas
    FOR EACH ROW
    EXECUTE FUNCTION fn_actualizar_updated_at();

DROP TRIGGER IF EXISTS trg_asistencias_updated_at ON asistencias;
CREATE TRIGGER trg_asistencias_updated_at
    BEFORE UPDATE ON asistencias
    FOR EACH ROW
    EXECUTE FUNCTION fn_actualizar_updated_at();

DROP TRIGGER IF EXISTS trg_justificativos_updated_at ON justificativos;
CREATE TRIGGER trg_justificativos_updated_at
    BEFORE UPDATE ON justificativos
    FOR EACH ROW
    EXECUTE FUNCTION fn_actualizar_updated_at();

DROP TRIGGER IF EXISTS trg_comunicados_updated_at ON comunicados;
CREATE TRIGGER trg_comunicados_updated_at
    BEFORE UPDATE ON comunicados
    FOR EACH ROW
    EXECUTE FUNCTION fn_actualizar_updated_at();

DROP TRIGGER IF EXISTS trg_incidencias_updated_at ON incidencias;
CREATE TRIGGER trg_incidencias_updated_at
    BEFORE UPDATE ON incidencias
    FOR EACH ROW
    EXECUTE FUNCTION fn_actualizar_updated_at();


-- ----------------------------------------------------------------------------
-- CASO DE USO 2 (AUDITORÍA): Registro automático INSERT/UPDATE/DELETE en JSONB
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION fn_auditar_cambios()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_registro_id       INTEGER;
    v_datos_anteriores  JSONB;
    v_datos_nuevos      JSONB;
BEGIN
    IF TG_OP = 'INSERT' THEN
        v_registro_id := NEW.id;
        v_datos_anteriores := NULL;
        v_datos_nuevos := to_jsonb(NEW);
    ELSIF TG_OP = 'UPDATE' THEN
        -- Solo registrar auditoría si efectivamente hubo cambio en la fila
        IF OLD IS NOT DISTINCT FROM NEW THEN
            RETURN NULL;
        END IF;
        v_registro_id := NEW.id;
        v_datos_anteriores := to_jsonb(OLD);
        v_datos_nuevos := to_jsonb(NEW);
    ELSIF TG_OP = 'DELETE' THEN
        v_registro_id := OLD.id;
        v_datos_anteriores := to_jsonb(OLD);
        v_datos_nuevos := NULL;
    END IF;

    INSERT INTO auditoria_sistema (
        tabla_nombre,
        operacion,
        registro_id,
        datos_anteriores,
        datos_nuevos,
        usuario_bd,
        fecha_evento
    ) VALUES (
        TG_TABLE_NAME,
        TG_OP,
        v_registro_id,
        v_datos_anteriores,
        v_datos_nuevos,
        CURRENT_USER,
        CURRENT_TIMESTAMP
    );

    RETURN NULL;
END;
$$;

DROP TRIGGER IF EXISTS trg_auditoria_incidencias ON incidencias;
CREATE TRIGGER trg_auditoria_incidencias
    AFTER INSERT OR UPDATE OR DELETE ON incidencias
    FOR EACH ROW
    EXECUTE FUNCTION fn_auditar_cambios();

DROP TRIGGER IF EXISTS trg_auditoria_asistencias ON asistencias;
CREATE TRIGGER trg_auditoria_asistencias
    AFTER INSERT OR UPDATE OR DELETE ON asistencias
    FOR EACH ROW
    EXECUTE FUNCTION fn_auditar_cambios();

DROP TRIGGER IF EXISTS trg_auditoria_justificativos ON justificativos;
CREATE TRIGGER trg_auditoria_justificativos
    AFTER INSERT OR UPDATE OR DELETE ON justificativos
    FOR EACH ROW
    EXECUTE FUNCTION fn_auditar_cambios();

DROP TRIGGER IF EXISTS trg_auditoria_usuarios ON usuarios;
CREATE TRIGGER trg_auditoria_usuarios
    AFTER INSERT OR UPDATE OR DELETE ON usuarios
    FOR EACH ROW
    EXECUTE FUNCTION fn_auditar_cambios();


-- ----------------------------------------------------------------------------
-- CASO DE USO 3 (VALIDACIÓN DINÁMICA): Reglas de negocio BEFORE INSERT/UPDATE
-- ----------------------------------------------------------------------------

-- Validación 3.1: En jornadas, hora_fin > hora_inicio y responsable activo.
CREATE OR REPLACE FUNCTION fn_validar_jornada()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_responsable_activo BOOLEAN;
BEGIN
    IF NEW.hora_fin <= NEW.hora_inicio THEN
        RAISE EXCEPTION 'Validación BD: La hora_fin (%) debe ser estrictamente mayor que hora_inicio (%).',
            NEW.hora_fin, NEW.hora_inicio;
    END IF;

    SELECT activo
      INTO v_responsable_activo
      FROM usuarios
     WHERE id = NEW.responsable_id;

    IF v_responsable_activo IS DISTINCT FROM TRUE THEN
        RAISE EXCEPTION 'Validación BD: El responsable_id=% no existe o se encuentra inactivo.',
            NEW.responsable_id;
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_validar_jornada ON jornadas;
CREATE TRIGGER trg_validar_jornada
    BEFORE INSERT OR UPDATE ON jornadas
    FOR EACH ROW
    EXECUTE FUNCTION fn_validar_jornada();


-- Validación 3.2: Impedir registrar/modificar asistencia en jornadas cerradas o inactivas,
-- o para usuarios inactivos. (Permite actualización automática a 'justificado' desde trigger interno).
CREATE OR REPLACE FUNCTION fn_validar_asistencia()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_jornada_estado VARCHAR(20);
    v_jornada_activa BOOLEAN;
    v_usuario_activo BOOLEAN;
BEGIN
    SELECT activo
      INTO v_usuario_activo
      FROM usuarios
     WHERE id = NEW.usuario_id;

    IF v_usuario_activo IS DISTINCT FROM TRUE THEN
        RAISE EXCEPTION 'Validación BD: No se puede registrar asistencia para un usuario inactivo (usuario_id=%).',
            NEW.usuario_id;
    END IF;

    -- Si la actualización proviene de un trigger interno (ej. aprobación de justificativo)
    -- pasando a estado 'justificado', se permite incluso si la jornada ya cerró.
    IF NOT (TG_OP = 'UPDATE' AND NEW.estado = 'justificado' AND pg_trigger_depth() > 1) THEN
        SELECT estado, activa
          INTO v_jornada_estado, v_jornada_activa
          FROM jornadas
         WHERE id = NEW.jornada_id;

        IF v_jornada_estado IS NULL THEN
            RAISE EXCEPTION 'Validación BD: La jornada_id=% no existe.', NEW.jornada_id;
        END IF;

        IF v_jornada_activa = FALSE OR v_jornada_estado IN ('cerrada', 'cancelada') THEN
            RAISE EXCEPTION 'Validación BD: No se permite registrar ni alterar asistencia en una jornada % o inactiva (jornada_id=%).',
                v_jornada_estado, NEW.jornada_id;
        END IF;
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_validar_asistencia ON asistencias;
CREATE TRIGGER trg_validar_asistencia
    BEFORE INSERT OR UPDATE ON asistencias
    FOR EACH ROW
    EXECUTE FUNCTION fn_validar_asistencia();


-- Validación 3.3: Impedir cerrar/resolver una incidencia sin comentario_resolucion,
-- impedir reabrir una incidencia cerrada, y sincronizar fecha_cierre.
CREATE OR REPLACE FUNCTION fn_validar_incidencia()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND OLD.estado = 'cerrada' AND NEW.estado <> 'cerrada' THEN
        RAISE EXCEPTION 'Validación BD: Una incidencia en estado cerrada no puede reabrirse directamente.';
    END IF;

    IF NEW.estado IN ('resuelta', 'cerrada') THEN
        IF NEW.comentario_resolucion IS NULL OR LENGTH(TRIM(NEW.comentario_resolucion)) = 0 THEN
            RAISE EXCEPTION 'Validación BD: No se puede cambiar la incidencia a estado % sin un comentario de resolución.',
                NEW.estado;
        END IF;

        IF NEW.fecha_cierre IS NULL THEN
            NEW.fecha_cierre := CURRENT_TIMESTAMP;
        END IF;
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_validar_incidencia ON incidencias;
CREATE TRIGGER trg_validar_incidencia
    BEFORE INSERT OR UPDATE ON incidencias
    FOR EACH ROW
    EXECUTE FUNCTION fn_validar_incidencia();


-- Validación 3.4: Al aprobar o rechazar un justificativo, exigir revisor y fijar fecha_revision.
CREATE OR REPLACE FUNCTION fn_validar_revision_justificativo()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF NEW.estado IN ('aprobado', 'rechazado') AND OLD.estado IS DISTINCT FROM NEW.estado THEN
        IF NEW.revisado_por IS NULL THEN
            RAISE EXCEPTION 'Validación BD: Para marcar un justificativo como % debe indicarse revisado_por.',
                NEW.estado;
        END IF;

        IF NEW.fecha_revision IS NULL THEN
            NEW.fecha_revision := CURRENT_TIMESTAMP;
        END IF;
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_validar_revision_justificativo ON justificativos;
CREATE TRIGGER trg_validar_revision_justificativo
    BEFORE UPDATE OF estado ON justificativos
    FOR EACH ROW
    EXECUTE FUNCTION fn_validar_revision_justificativo();


-- ----------------------------------------------------------------------------
-- CASO DE USO 4 (SINCRONIZACIÓN AUTOMÁTICA): Historial, asistencias y notificaciones
-- ----------------------------------------------------------------------------

-- Sincronización 4.1: Al crear una incidencia o cambiar su estado, insertar registro en
-- historial_incidencias y notificar automáticamente al usuario que la reportó.
CREATE OR REPLACE FUNCTION fn_sincronizar_incidencia_historial_y_notificacion()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_comentario    TEXT;
    v_usuario_actor INTEGER;
BEGIN
    IF TG_OP = 'INSERT' THEN
        INSERT INTO historial_incidencias (
            incidencia_id,
            usuario_id,
            comentario,
            estado_anterior,
            estado_nuevo,
            fecha_actualizacion
        ) VALUES (
            NEW.id,
            NEW.reportado_por,
            'Incidencia registrada en el sistema.',
            NULL,
            NEW.estado,
            CURRENT_TIMESTAMP
        );

        INSERT INTO notificaciones (
            usuario_id,
            tipo,
            titulo,
            mensaje,
            referencia_tabla,
            referencia_id
        ) VALUES (
            NEW.reportado_por,
            'incidencia',
            'Incidencia registrada: ' || NEW.codigo_ticket,
            'Tu reporte "' || NEW.titulo || '" fue registrado con estado "' || NEW.estado || '".',
            'incidencias',
            NEW.id
        );

        IF NEW.asignado_a IS NOT NULL AND NEW.asignado_a <> NEW.reportado_por THEN
            INSERT INTO notificaciones (
                usuario_id,
                tipo,
                titulo,
                mensaje,
                referencia_tabla,
                referencia_id
            ) VALUES (
                NEW.asignado_a,
                'incidencia',
                'Incidencia asignada: ' || NEW.codigo_ticket,
                'Se te asignó la incidencia "' || NEW.titulo || '" (prioridad: ' || NEW.prioridad || ').',
                'incidencias',
                NEW.id
            );
        END IF;

    ELSIF TG_OP = 'UPDATE' AND OLD.estado IS DISTINCT FROM NEW.estado THEN
        v_usuario_actor := COALESCE(NEW.asignado_a, NEW.reportado_por);
        v_comentario := CASE
            WHEN NEW.comentario_resolucion IS NOT NULL AND LENGTH(TRIM(NEW.comentario_resolucion)) > 0
                THEN NEW.comentario_resolucion
            ELSE 'Cambio automático de estado de "' || OLD.estado || '" a "' || NEW.estado || '".'
        END;

        INSERT INTO historial_incidencias (
            incidencia_id,
            usuario_id,
            comentario,
            estado_anterior,
            estado_nuevo,
            fecha_actualizacion
        ) VALUES (
            NEW.id,
            v_usuario_actor,
            v_comentario,
            OLD.estado,
            NEW.estado,
            CURRENT_TIMESTAMP
        );

        INSERT INTO notificaciones (
            usuario_id,
            tipo,
            titulo,
            mensaje,
            referencia_tabla,
            referencia_id
        ) VALUES (
            NEW.reportado_por,
            'incidencia',
            'Actualización de ticket ' || NEW.codigo_ticket,
            'La incidencia "' || NEW.titulo || '" cambió de "' || OLD.estado || '" a "' || NEW.estado || '".',
            'incidencias',
            NEW.id
        );
    END IF;

    RETURN NULL;
END;
$$;

DROP TRIGGER IF EXISTS trg_sync_incidencia_historial_notificacion ON incidencias;
CREATE TRIGGER trg_sync_incidencia_historial_notificacion
    AFTER INSERT OR UPDATE OF estado ON incidencias
    FOR EACH ROW
    EXECUTE FUNCTION fn_sincronizar_incidencia_historial_y_notificacion();


-- Sincronización 4.2: Cuando un justificativo pasa a 'aprobado', actualizar automáticamente
-- el estado de la fila en asistencias a 'justificado' y notificar al usuario.
CREATE OR REPLACE FUNCTION fn_sincronizar_justificativo_estado()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_usuario_id INTEGER;
BEGIN
    SELECT usuario_id
      INTO v_usuario_id
      FROM asistencias
     WHERE id = NEW.asistencia_id;

    IF NEW.estado = 'aprobado' AND OLD.estado IS DISTINCT FROM 'aprobado' THEN
        UPDATE asistencias
           SET estado = 'justificado',
               observaciones = TRIM(BOTH ' |' FROM COALESCE(observaciones, '') || ' | Justificado automáticamente (justificativo #' || NEW.id || ')')
         WHERE id = NEW.asistencia_id;

        IF v_usuario_id IS NOT NULL THEN
            INSERT INTO notificaciones (
                usuario_id,
                tipo,
                titulo,
                mensaje,
                referencia_tabla,
                referencia_id
            ) VALUES (
                v_usuario_id,
                'asistencia',
                'Justificativo aprobado',
                'Tu justificativo #' || NEW.id || ' fue aprobado y tu asistencia se actualizó a "justificado".',
                'justificativos',
                NEW.id
            );
        END IF;

    ELSIF NEW.estado = 'rechazado' AND OLD.estado IS DISTINCT FROM 'rechazado' THEN
        IF v_usuario_id IS NOT NULL THEN
            INSERT INTO notificaciones (
                usuario_id,
                tipo,
                titulo,
                mensaje,
                referencia_tabla,
                referencia_id
            ) VALUES (
                v_usuario_id,
                'asistencia',
                'Justificativo rechazado',
                'Tu justificativo #' || NEW.id || ' fue rechazado. Motivo de revisión: ' || COALESCE(NEW.comentario_revision, 'Sin observaciones.'),
                'justificativos',
                NEW.id
            );
        END IF;
    END IF;

    RETURN NULL;
END;
$$;

DROP TRIGGER IF EXISTS trg_sync_justificativo_estado ON justificativos;
CREATE TRIGGER trg_sync_justificativo_estado
    AFTER UPDATE OF estado ON justificativos
    FOR EACH ROW
    EXECUTE FUNCTION fn_sincronizar_justificativo_estado();


-- Sincronización 4.3: Generar notificación automática cuando un usuario recibe un retardo o ausencia.
CREATE OR REPLACE FUNCTION fn_notificar_asistencia_evento()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_jornada_nombre VARCHAR(120);
BEGIN
    IF NEW.estado IN ('ausente', 'retardo') THEN
        SELECT nombre INTO v_jornada_nombre FROM jornadas WHERE id = NEW.jornada_id;

        INSERT INTO notificaciones (
            usuario_id,
            tipo,
            titulo,
            mensaje,
            referencia_tabla,
            referencia_id
        ) VALUES (
            NEW.usuario_id,
            'asistencia',
            'Registro de ' || NEW.estado,
            'Se registró estado "' || NEW.estado || '" en la jornada "' || COALESCE(v_jornada_nombre, 'N/D') || '".',
            'asistencias',
            NEW.id
        );
    END IF;

    RETURN NULL;
END;
$$;

DROP TRIGGER IF EXISTS trg_notificar_asistencia_evento ON asistencias;
CREATE TRIGGER trg_notificar_asistencia_evento
    AFTER INSERT ON asistencias
    FOR EACH ROW
    EXECUTE FUNCTION fn_notificar_asistencia_evento();


-- Sincronización 4.4: Generar notificación automática al destinatario cuando llega un mensaje interno.
CREATE OR REPLACE FUNCTION fn_notificar_mensaje_nuevo()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_remitente_nombre TEXT;
BEGIN
    SELECT nombres || ' ' || apellidos
      INTO v_remitente_nombre
      FROM usuarios
     WHERE id = NEW.remitente_id;

    INSERT INTO notificaciones (
        usuario_id,
        tipo,
        titulo,
        mensaje,
        referencia_tabla,
        referencia_id
    ) VALUES (
        NEW.destinatario_id,
        'mensaje',
        'Nuevo mensaje: ' || NEW.asunto,
        'Has recibido un mensaje interno de ' || COALESCE(v_remitente_nombre, 'Usuario #' || NEW.remitente_id) || '.',
        'mensajes',
        NEW.id
    );

    RETURN NULL;
END;
$$;

DROP TRIGGER IF EXISTS trg_notificar_mensaje_nuevo ON mensajes;
CREATE TRIGGER trg_notificar_mensaje_nuevo
    AFTER INSERT ON mensajes
    FOR EACH ROW
    EXECUTE FUNCTION fn_notificar_mensaje_nuevo();
