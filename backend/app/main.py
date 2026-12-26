"""FastAPI application bootstrap for Forest LiDAR GIS 3D (3-layer, DB-only PostGIS)."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router as api_router
from app.dependencies import get_db_repository

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db_repo = get_db_repository()
    try:
        db_repo.initialize()
        db_repo.seed_builtin_datasets()
    except Exception as exc:
        logger.warning("PostGIS startup init/seed skipped (check DATABASE_URL): %s", exc)
    try:
        yield
    finally:
        db_repo.close()


app = FastAPI(
    title="Forest LiDAR GIS 3D API",
    description=(
        "API xử lý LiDAR rừng theo kiến trúc 3 tầng (API -> Service -> Repository), "
        "lưu trữ 100% trong PostgreSQL/PostGIS (không dùng file store khi chạy)."
    ),
    version="3.0.0",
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
