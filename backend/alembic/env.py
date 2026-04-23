"""
Alembic environment configuration — ARHIA v11.1
Lee DATABASE_URL desde el .env para que funcione en dev y produccion.
"""
import os
import sys
from logging.config import fileConfig
from pathlib import Path

from sqlalchemy import engine_from_config, pool
from alembic import context

# Agregar el directorio backend al path para importar los modelos
sys.path.insert(0, str(Path(__file__).parent.parent))

# Cargar variables de entorno desde .env
env_path = Path(__file__).parent.parent / ".env"
if env_path.exists():
    with open(env_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                os.environ.setdefault(key.strip(), value.strip())

# Importar todos los modelos para que Alembic los detecte
from app.models.chat import Base as ChatBase
from app.models.user_profile import Base as ProfileBase

# Combinar los metadatos de todos los modelos
from sqlalchemy import MetaData
target_metadata = ChatBase.metadata
# Merge profile tables into the same metadata
for table in ProfileBase.metadata.tables.values():
    table.tometadata(target_metadata)

# Alembic config
config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Usar DATABASE_URL del entorno si esta disponible
database_url = os.environ.get("DATABASE_URL", config.get_main_option("sqlalchemy.url"))
# Asegurarse de usar el driver correcto para asyncpg si es necesario
if database_url and database_url.startswith("postgresql://"):
    # Alembic usa psycopg2 sincrono — no asyncpg
    database_url = database_url.replace("postgresql+asyncpg://", "postgresql://")

config.set_main_option("sqlalchemy.url", database_url)


def run_migrations_offline() -> None:
    """Corre migraciones en modo offline (sin conexion activa)."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Corre migraciones en modo online (con conexion activa)."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
