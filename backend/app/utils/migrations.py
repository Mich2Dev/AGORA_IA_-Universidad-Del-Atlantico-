"""
Auto-migrations para SQLite — ARHIA v11.1
Corre al arrancar el servidor y aplica columnas/tablas faltantes sin borrar datos.
No reemplaza Alembic en produccion con PostgreSQL, pero es suficiente para SQLite.

Cada migracion tiene:
  - version: identificador unico (string)
  - description: que hace
  - sql: sentencia SQL a ejecutar

El sistema registra las migraciones aplicadas en la tabla _migrations
para no repetirlas en reinicios.
"""

import logging
from sqlalchemy import create_engine, text, inspect

logger = logging.getLogger("ARHIA.migrations")

# -----------------------------------------------------------------------------
# REGISTRO DE MIGRACIONES
# Agregar nuevas migraciones al final — nunca modificar las existentes
# -----------------------------------------------------------------------------
MIGRATIONS = [
    {
        "version": "001",
        "description": "Crear tabla user_profiles base",
        "sql": """
            CREATE TABLE IF NOT EXISTS user_profiles (
                student_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT,
                preferences TEXT DEFAULT '{}',
                interaction_patterns TEXT DEFAULT '{}',
                model_interpretation TEXT DEFAULT '{}',
                total_interactions INTEGER DEFAULT 0,
                total_messages INTEGER DEFAULT 0,
                avg_satisfaction REAL DEFAULT 0.0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                last_active TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """
    },
    {
        "version": "002",
        "description": "Crear tabla chat_sessions base",
        "sql": """
            CREATE TABLE IF NOT EXISTS chat_sessions (
                id TEXT PRIMARY KEY,
                student_id TEXT NOT NULL,
                title TEXT NOT NULL DEFAULT 'Chat general',
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """
    },
    {
        "version": "003",
        "description": "Crear tabla chat_messages base",
        "sql": """
            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (chat_id) REFERENCES chat_sessions(id) ON DELETE CASCADE
            )
        """
    },
    {
        "version": "004",
        "description": "Agregar columna data_consent_at a user_profiles (Ley 1581/2012)",
        "sql": "ALTER TABLE user_profiles ADD COLUMN data_consent_at TIMESTAMP"
    },
    {
        "version": "005",
        "description": "Agregar columna data_consent_version a user_profiles",
        "sql": "ALTER TABLE user_profiles ADD COLUMN data_consent_version TEXT"
    },
    {
        "version": "006",
        "description": "Crear tabla user_interactions",
        "sql": """
            CREATE TABLE IF NOT EXISTS user_interactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id TEXT NOT NULL,
                message_type TEXT NOT NULL,
                topic TEXT,
                message_length INTEGER NOT NULL,
                response_time_ms INTEGER,
                time_of_day TEXT,
                day_of_week TEXT,
                user_satisfaction REAL,
                was_helpful TEXT,
                follow_up_question TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (student_id) REFERENCES user_profiles(student_id) ON DELETE CASCADE
            )
        """
    },
    {
        "version": "007",
        "description": "Crear tabla user_feedback",
        "sql": """
            CREATE TABLE IF NOT EXISTS user_feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id TEXT NOT NULL,
                feedback_type TEXT NOT NULL,
                rating INTEGER NOT NULL,
                comment TEXT,
                topic TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (student_id) REFERENCES user_profiles(student_id) ON DELETE CASCADE
            )
        """
    },
]


def run_migrations(database_url: str) -> None:
    """
    Aplica todas las migraciones pendientes al arrancar.
    Seguro de correr multiples veces — solo aplica las que faltan.
    """
    engine = create_engine(database_url, connect_args={"check_same_thread": False})

    with engine.connect() as conn:
        # Crear tabla de control de migraciones si no existe
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS _migrations (
                version TEXT PRIMARY KEY,
                description TEXT,
                applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """))
        conn.commit()

        # Obtener migraciones ya aplicadas
        applied = {
            row[0] for row in conn.execute(text("SELECT version FROM _migrations")).fetchall()
        }

        pending = [m for m in MIGRATIONS if m["version"] not in applied]

        if not pending:
            logger.info(f"[MIGRATIONS] Todo al dia — {len(applied)} migraciones aplicadas.")
            return

        logger.info(f"[MIGRATIONS] Aplicando {len(pending)} migracion(es) pendiente(s)...")

        for migration in pending:
            try:
                # ALTER TABLE puede fallar si la columna ya existe (SQLite no tiene IF NOT EXISTS para columnas)
                # En ese caso ignoramos el error y marcamos como aplicada de todas formas
                conn.execute(text(migration["sql"]))
                conn.execute(
                    text("INSERT INTO _migrations (version, description) VALUES (:v, :d)"),
                    {"v": migration["version"], "d": migration["description"]}
                )
                conn.commit()
                logger.info(f"[MIGRATIONS] v{migration['version']} OK — {migration['description']}")
            except Exception as e:
                # Columna ya existe u otro error no critico — marcar como aplicada y continuar
                conn.rollback()
                if "duplicate column" in str(e).lower() or "already exists" in str(e).lower():
                    try:
                        conn.execute(
                            text("INSERT OR IGNORE INTO _migrations (version, description) VALUES (:v, :d)"),
                            {"v": migration["version"], "d": migration["description"]}
                        )
                        conn.commit()
                        logger.info(f"[MIGRATIONS] v{migration['version']} ya existia — marcada como aplicada.")
                    except Exception:
                        pass
                else:
                    logger.error(f"[MIGRATIONS] Error en v{migration['version']}: {e}")
