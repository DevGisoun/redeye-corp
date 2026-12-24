"""Explicit PostgreSQL connections. Import and /health never contact the DB."""

import os
from functools import cache

from sqlalchemy import URL, create_engine
from sqlalchemy.engine import Engine


class ConfigurationError(Exception):
    pass


@cache
def get_engine() -> Engine:
    keys = ("DB_HOST", "DB_PORT", "DB_NAME", "DB_USER", "DB_PASSWORD")
    if any(not os.getenv(key) for key in keys) or os.getenv("DB_USER") != "redeye_app":
        raise ConfigurationError("Invalid application DB configuration")
    try:
        port = int(os.environ["DB_PORT"])
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError:
        raise ConfigurationError("Invalid DB_PORT") from None
    url = URL.create(
        "postgresql+psycopg",
        username=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        database=os.environ["DB_NAME"],
        host=os.environ["DB_HOST"],
        port=port,
    )
    return create_engine(
        url, hide_parameters=True, pool_pre_ping=True, connect_args={"connect_timeout": 4}
    )
