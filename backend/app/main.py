"""FastAPI application bootstrap for Forest LiDAR GIS 3D (3-layer backend)."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router as api_router
from app.config import POSTGIS_REQUIRED
from app.dependencies import get_spatial_db_repository

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db_repo = get_spatial_db_repository()
    if db_repo.enabled:
        try:
            db_repo.initialize()
        except Exception as exc:
            if POSTGIS_REQUIRED:
                raise
            logger.warning("PostGIS initialization deferred (falling back to file_store): %s", exc)
    try:
        yield
    finally:
        db_repo.close()


app = FastAPI(
    title="Forest LiDAR GIS 3D API",
    description=(
        "API xử lý LiDAR rừng theo kiến trúc 3 tầng (API -> Service -> Repository), "
        "hỗ trợ File Store cô lập mã băm và tùy chọn PostgreSQL/PostGIS."
    ),
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)
