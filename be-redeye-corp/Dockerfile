FROM python:3.14.11-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /usr/local/bin/uv
WORKDIR /srv

COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-cache --no-install-project

COPY alembic.ini ./
COPY app/ ./app/
COPY migrations/ ./migrations/
RUN chmod -R a+rX app migrations alembic.ini
USER 10001:10001
EXPOSE 8000
CMD ["/srv/.venv/bin/uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
