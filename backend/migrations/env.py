from alembic import context

from app.db import models  # noqa: F401  (registers tables on the metadata)
from app.db.base import Base, get_engine

target_metadata = Base.metadata


def run() -> None:
    with get_engine().connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    raise SystemExit("Offline mode is not supported; run against a database.")
run()
