"""
Punto de acceso directo para operaciones de base de datos PostgreSQL desde la raíz de GACRI.
"""

from src.database.database import (
    BASE_DIR,
    DATA_DIR,
    SCHEMA_PATH,
    SCHEMA_SQL,
    get_connection,
    get_db_config,
    hash_password,
    init_db,
    seed_initial_data,
    verify_password,
)

__all__ = [
    "BASE_DIR",
    "DATA_DIR",
    "SCHEMA_PATH",
    "SCHEMA_SQL",
    "get_connection",
    "get_db_config",
    "hash_password",
    "init_db",
    "seed_initial_data",
    "verify_password",
]

if __name__ == "__main__":
    config = get_db_config()
    target = config.get("dsn") or f"{config['user']}@{config['host']}:{config['port']}/{config['dbname']}"
    conn = init_db()
    try:
        with conn.cursor() as cur:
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
        print(f"Base de datos PostgreSQL inicializada en: {target}")
        print(
            f"Tablas: {stats['tablas']} | Índices: {stats['indices']} | Triggers: {stats['triggers']}"
        )
    finally:
        conn.close()
