"""
Punto de acceso directo para operaciones de base de datos desde la raíz de GACRI.
"""

from src.database.database import (
    BASE_DIR,
    DATA_DIR,
    DEFAULT_DB_PATH,
    get_connection,
    init_db,
    hash_password,
    SCHEMA_SQL,
    seed_initial_data
)

if __name__ == "__main__":
    conn = init_db()
    cur = conn.cursor()
    cur.execute("SELECT name, type FROM sqlite_master WHERE type IN ('table', 'index', 'trigger') ORDER BY type, name")
    items = cur.fetchall()
    counts = {"table": 0, "index": 0, "trigger": 0}
    for item in items:
        if not item["name"].startswith("sqlite_"):
            counts[item["type"]] += 1
    print(f"Base de datos inicializada en: {DEFAULT_DB_PATH}")
    print(f"Tablas: {counts['table']} | Índices: {counts['index']} | Triggers: {counts['trigger']}")
    conn.close()
