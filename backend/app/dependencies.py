"""Dependency injection container wiring the DB-only PostGIS repository to Services."""

from __future__ import annotations

from functools import lru_cache
from fastapi import Depends

from app.config import DATABASE_URL
from app.repositories.interfaces import ForestDatabaseRepository
from app.repositories.postgis_repo import PostGISRepository
from app.services.dataset_service import DatasetService
from app.services.export_service import ExportService
from app.services.forest_service import ForestPipelineService


@lru_cache(maxsize=1)
def get_db_repository() -> ForestDatabaseRepository:
    return PostGISRepository(database_url=DATABASE_URL)


def get_dataset_service(
    db_repo: ForestDatabaseRepository = Depends(get_db_repository),
) -> DatasetService:
    return DatasetService(db_repo=db_repo)


def get_export_service(
    db_repo: ForestDatabaseRepository = Depends(get_db_repository),
) -> ExportService:
    return ExportService(db_repo=db_repo)


def get_forest_service(
    db_repo: ForestDatabaseRepository = Depends(get_db_repository),
) -> ForestPipelineService:
    return ForestPipelineService(db_repo=db_repo)


def reset_dependencies() -> None:
    """Clear cached repository singleton (useful in tests)."""
    get_db_repository.cache_clear()
