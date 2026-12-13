import os

from alembic import context
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.pool import NullPool

value = os.environ.get("DATABASE_URL")
if not value:
    raise RuntimeError("Set DATABASE_URL to a PostgreSQL connection URL before running migrations.")
url = make_url(value)
if url.drivername != "postgresql+psycopg":
    raise RuntimeError("DATABASE_URL must use the postgresql+psycopg scheme.")

# Callers can supply metadata for an optional schema compatibility check.
options = {
    "target_metadata": context.config.attributes.get("target_metadata"),
    "compare_type": True,
}

if context.is_offline_mode():
    context.configure(url=url, literal_binds=True, **options)
    with context.begin_transaction():
        context.run_migrations()
else:
    engine = create_engine(url, poolclass=NullPool)
    try:
        with engine.connect() as connection:
            context.configure(connection=connection, **options)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()
