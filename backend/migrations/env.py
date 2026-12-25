from alembic import context

import qt.models  # noqa: F401
from qt.db import Base, engine

with engine.connect() as conn:
    context.configure(connection=conn, target_metadata=Base.metadata, render_as_batch=True)
    with context.begin_transaction():
        context.run_migrations()
