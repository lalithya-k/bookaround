import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from app.routers import auth, users, bookshelf, catalogue, borrowing, companion, coordination, copies, dashboard, discovery, locations, memories, payments, voice

from app.database import get_connection
from app.deployment import validate_production
from app.migrations import migration_files
from app.routers import reading_voice
from app.routers import social

@asynccontextmanager
async def lifespan(_app):
    validate_production()
    yield


app = FastAPI(title="BookAround API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in os.getenv(
        "CORS_ALLOWED_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173",
    ).split(",") if origin.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(RequestValidationError)
async def safe_validation_error(_request: Request, exc: RequestValidationError):
    # Pydantic's default errors echo input, including passwords and private text.
    return JSONResponse(status_code=422, content={"detail": [
        {"loc": list(error["loc"]), "msg": error["msg"], "type": error["type"]}
        for error in exc.errors()
    ]})


@app.middleware("http")
async def private_response_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response

app.include_router(users.router)
app.include_router(auth.router)
app.include_router(catalogue.router)
app.include_router(copies.router)
app.include_router(borrowing.router)
app.include_router(coordination.router)
app.include_router(dashboard.router)
app.include_router(payments.router)
app.include_router(voice.router)
app.include_router(locations.router)
app.include_router(discovery.router)
app.include_router(bookshelf.router)
app.include_router(companion.router)
app.include_router(memories.router)
app.include_router(reading_voice.router)
app.include_router(social.router)

@app.get("/health")
def health_check():
    return {"status": "ok"}


@app.get("/db-health")
def database_health_check():
    with get_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT 1")
            result = cursor.fetchone()

    return {
        "status": "ok",
        "database": result[0]
    }


@app.get("/ready")
def readiness_check():
    try:
        with get_connection() as conn, conn.cursor() as cursor:
            cursor.execute("SELECT version FROM schema_migrations")
            applied = {row[0] for row in cursor.fetchall()}
        if any(path.name not in applied for path in migration_files()):
            return JSONResponse(status_code=503, content={"status": "unavailable"})
    except Exception:
        return JSONResponse(status_code=503, content={"status": "unavailable"})
    return {"status": "ok"}
