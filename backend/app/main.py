"""FastAPI entry point and application factory for SIGHTGUARD AI."""

from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.analytics import router as analytics_router
from app.api.audit import router as audit_router
from app.api.auth import router as auth_router
from app.api.behaviour import router as behaviour_router
from app.api.camera import router as camera_router
from app.api.cameras import router as cameras_router
from app.api.health import router as health_router
from app.api.incidents import router as incidents_router
from app.api.notifications import router as notifications_router
from app.api.profiles import router as profiles_router
from app.api.vision import router as vision_router
from app.api.ws import router as ws_router
from app.core.config import get_settings
from app.core.logging import setup_logging
from app.database.migrations import run_migrations
from app.detection.pose_estimator import download_pose_landmarker_model
from app.vision.camera import camera_manager
from app.vision.multi_camera import multi_camera_manager
from app.vision.shared_engine import shared_vision_engine

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize logging, validate production secrets, run DB migrations, and bind CV engine."""
    settings = get_settings()
    setup_logging(settings.log_level, settings.log_format)
    # Enforce secret presence immediately in production before serving traffic
    _ = settings.get_jwt_secret()
    run_migrations()
    if settings.auto_download_pose_model and not shared_vision_engine.pose_estimator.model_loaded:
        if not shared_vision_engine.pose_estimator.model_path.exists():
            try:
                download_pose_landmarker_model(shared_vision_engine.pose_estimator.model_path)
            except Exception as exc:
                logger.warning(
                    "Startup PoseLandmarker download failed (staying in degraded_no_model): %s",
                    exc,
                )
    if shared_vision_engine.pose_estimator.status != "ready":
        shared_vision_engine.pose_estimator.reload()
    camera_manager.pipeline.set_vision_hook(shared_vision_engine.process)
    logger.info("%s v%s initialized (%s)", settings.app_name, settings.app_version, settings.app_env)
    yield
    camera_manager.shutdown()
    multi_camera_manager.shutdown()
    camera_manager.pipeline.set_vision_hook(None)
    shared_vision_engine.close()
    logger.info("%s shutting down cleanly.", settings.app_name)


def create_app() -> FastAPI:
    """Construct and configure the SIGHTGUARD AI FastAPI application."""
    settings = get_settings()
    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="One Camera. Multiple Intelligence Systems. Shared CV backend for SIGHTGUARD AI.",
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled server exception: %s", exc)
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error."},
        )

    application.include_router(health_router)
    application.include_router(auth_router)
    application.include_router(camera_router)
    application.include_router(cameras_router)
    application.include_router(vision_router)
    application.include_router(behaviour_router)
    application.include_router(incidents_router)
    application.include_router(notifications_router)
    application.include_router(profiles_router)
    application.include_router(analytics_router)
    application.include_router(audit_router)
    application.include_router(ws_router)
    return application


app = create_app()
