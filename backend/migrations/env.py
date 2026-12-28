import re

from alembic import context
from sqlalchemy import create_engine, pool

from claimgraph.config import get_settings

url = re.sub(r"^postgres(ql)?://", "postgresql+psycopg://", get_settings().database_url)
engine = create_engine(url, poolclass=pool.NullPool)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=None)
    with context.begin_transaction():
        context.run_migrations()
