from alembic import context
from sqlalchemy import create_engine

import app.models  # noqa: F401  registers every table
from app.core.config import get_settings
from app.core.db import Base

with create_engine(get_settings().owner_database_url.get_secret_value()).connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
