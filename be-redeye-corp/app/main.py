from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.api import router
from app.db import ConfigurationError
from app.sessions import Rejected

app = FastAPI(openapi_url=None)


@app.exception_handler(ConfigurationError)
@app.exception_handler(SQLAlchemyError)
async def storage_error(request: Request, exc: Exception) -> JSONResponse:
    code = "DB_UNAVAILABLE"
    if isinstance(exc, ConfigurationError):
        code = "DB_CONFIG"
    elif getattr(getattr(exc, "orig", None), "sqlstate", None) in {"42P01", "42703"}:
        code = "SCHEMA_NOT_READY"
    return JSONResponse({"error": code}, status_code=503)


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


app.include_router(router)


@app.exception_handler(RequestValidationError)
async def invalid_input(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse({"error": "INVALID_REQUEST"}, status_code=422)


@app.exception_handler(Rejected)
async def rejected(request: Request, exc: Rejected) -> JSONResponse:
    return JSONResponse({"error": exc.code}, status_code=exc.status)
