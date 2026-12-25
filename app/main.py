"""FastAPI entry point for the Multi-Person Exchange Platform."""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.config import get_settings
from app.database import Base, SessionLocal, engine
from app.routers import auth, exchanges, graph, items, offers, users
from app.seed import seed_demo_data
from app.services.exchange_service import ServiceError

STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    if settings.auto_create_tables:
        Base.metadata.create_all(bind=engine)
    if settings.auto_seed:
        with SessionLocal() as db:
            seed_demo_data(db)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="REST API for matching 2-way and 3-way item trades using a directed graph.",
        lifespan=lifespan,
    )

    @app.exception_handler(ServiceError)
    async def service_error_handler(_request: Request, exc: ServiceError):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})

    app.include_router(auth.router)
    app.include_router(users.router)
    app.include_router(items.router)
    app.include_router(offers.router)
    app.include_router(graph.router)
    app.include_router(exchanges.router)

    @app.get("/api/health", tags=["Health"])
    def health_check():
        with SessionLocal() as db:
            db.execute(text("SELECT 1"))
            dialect = db.bind.dialect.name if db.bind is not None else "unknown"
        return {"status": "ok", "database": dialect, "version": settings.app_version}

    @app.post("/api/demo/reset", tags=["Health"])
    def reset_demo_database():
        """Reset all tables and reload the default 3-way & 2-way demo scenario."""
        if not settings.allow_demo_reset:
            return JSONResponse(
                status_code=403,
                content={"detail": "Demo reset endpoint is disabled in this environment."},
            )
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        with SessionLocal() as db:
            seed_demo_data(db)
        return {"status": "reset", "message": "Demo dataset reloaded."}

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

        @app.get("/", include_in_schema=False)
        def serve_index():
            return FileResponse(STATIC_DIR / "index.html")

        @app.get("/favicon.ico", include_in_schema=False)
        def favicon():
            return Response(status_code=204)

    return app


app = create_app()
