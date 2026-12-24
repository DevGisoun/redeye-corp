from alembic import context
from alembic.util import CommandError
from sqlalchemy.exc import SQLAlchemyError

from app.db import ConfigurationError, get_engine

try:
    with get_engine().connect() as connection:
        context.configure(connection=connection)
        with context.begin_transaction():
            if connection.exec_driver_sql("SELECT current_schema()").scalar() != "poc":
                raise CommandError("Prepare the poc schema first")
            context.run_migrations()
except ConfigurationError, SQLAlchemyError:
    raise CommandError("Migration failed. Check DB configuration, role and schema.") from None
