"""FastAPI entrypoint wiring database, drivers, telemetry, routers, and error handlers."""

from contextlib import asynccontextmanager
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .auth import seed_default_users
from .config import get_settings
from .database import Base, get_engine, get_session_factory
from .drivers.base import (
    DriverError,
    HypervisorConnectionError,
    InvalidStateTransitionError,
    ResourceAlreadyExistsError,
    ResourceNotFoundError,
)
from .drivers.factory import get_driver
from .routers import (
    audit_router,
    auth_router,
    host_router,
    monitoring_router,
    network_router,
    schedules_router,
    storage_router,
    templates_router,
    vm_router,
    vnc_router,
)
from .services.cloud_init import seed_default_templates
from .services.snapshot_scheduler import SnapshotSchedulerService
from .services.telemetry import TelemetryService, seed_default_alert_rules


def configure_logging() -> None:
    settings = get_settings()
    log_dir = Path(__file__).resolve().parents[1] / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s - %(message)s")

    root_logger = logging.getLogger("kvm_orbit")
    root_logger.setLevel(getattr(logging, settings.log_level.upper(), logging.INFO))
    if not root_logger.handlers:
        stream_handler = logging.StreamHandler()
        stream_handler.setFormatter(fmt)
        file_handler = RotatingFileHandler(log_dir / "kvm_orbit.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
        file_handler.setFormatter(fmt)
        root_logger.addHandler(stream_handler)
        root_logger.addHandler(file_handler)


def create_app(*, enable_background_telemetry: bool = True) -> FastAPI:
    configure_logging()
    settings = get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        engine = get_engine()
        Base.metadata.create_all(bind=engine)
        SessionLocal = get_session_factory()
        db = SessionLocal()
        try:
            seed_default_users(db)
            seed_default_alert_rules(db)
            seed_default_templates(db)
        finally:
            db.close()

        driver = get_driver()
        telemetry = TelemetryService(driver)
        scheduler = SnapshotSchedulerService(driver)
        app.state.telemetry = telemetry
        app.state.scheduler = scheduler
        if enable_background_telemetry:
            telemetry.start()
            scheduler.start()
        try:
            yield
        finally:
            await telemetry.stop()
            await scheduler.stop()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Plateforme complète d'administration et de supervision temps réel pour KVM/libvirt.",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Global domain exception mapping
    @app.exception_handler(HypervisorConnectionError)
    async def handle_conn_error(_: Request, exc: HypervisorConnectionError):
        return JSONResponse(status_code=503, content={"detail": str(exc), "error_type": "hypervisor_connection"})

    @app.exception_handler(ResourceNotFoundError)
    async def handle_not_found(_: Request, exc: ResourceNotFoundError):
        return JSONResponse(status_code=404, content={"detail": str(exc), "error_type": "not_found"})

    @app.exception_handler(ResourceAlreadyExistsError)
    async def handle_conflict_exists(_: Request, exc: ResourceAlreadyExistsError):
        return JSONResponse(status_code=409, content={"detail": str(exc), "error_type": "already_exists"})

    @app.exception_handler(InvalidStateTransitionError)
    async def handle_invalid_state(_: Request, exc: InvalidStateTransitionError):
        return JSONResponse(status_code=409, content={"detail": str(exc), "error_type": "invalid_state"})

    @app.exception_handler(DriverError)
    async def handle_driver_error(_: Request, exc: DriverError):
        return JSONResponse(status_code=400, content={"detail": str(exc), "error_type": "driver_error"})

    @app.get("/api/v1/health", tags=["Santé"])
    def health():
        return {"status": "ok", "driver": settings.kvm_driver, "version": settings.app_version}

    app.include_router(auth_router.router)
    app.include_router(host_router.router)
    app.include_router(vm_router.router)
    app.include_router(storage_router.router)
    app.include_router(network_router.router)
    app.include_router(monitoring_router.router)
    app.include_router(audit_router.router)
    app.include_router(templates_router.router)
    app.include_router(schedules_router.router)
    app.include_router(vnc_router.router)

    dist_dir = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if dist_dir.is_dir():
        assets_dir = dist_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str):
            if full_path.startswith(("api/", "ws/")):
                raise HTTPException(status_code=404, detail="Endpoint introuvable")
            candidate = (dist_dir / full_path).resolve()
            if full_path and candidate.is_file() and dist_dir.resolve() in candidate.parents:
                return FileResponse(str(candidate))
            return FileResponse(str(dist_dir / "index.html"))

    return app


app = create_app()
