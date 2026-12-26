"""Dependency injection container wiring Repositories (Layer 3) to Services (Layer 2)."""

from __future__ import annotations

from functools import lru_cache

from app.config import DATABASE_URL
from app.repositories.file_artifact_repo import FileArtifactRepository
from app.repositories.file_dataset_repo import FileDatasetRepository
from app.repositories.interfaces import (
    ArtifactRepository,
    DatasetRepository,
    SpatialDatabaseRepository,
)
from app.repositories.null_spatial_db_repo import NullSpatialDatabaseRepository
from app.repositories.postgis_repo import PostGISRepository
from app.services.dataset_service import DatasetService
from app.services.export_service import ExportService
from app.services.forest_service import ForestPipelineService


@lru_cache(maxsize=1)
def get_dataset_repository() -> DatasetRepository:
    return FileDatasetRepository()


@lru_cache(maxsize=1)
def get_artifact_repository() -> ArtifactRepository:
    return FileArtifactRepository()


@lru_cache(maxsize=1)
def get_spatial_db_repository() -> SpatialDatabaseRepository:
    if DATABASE_URL:
        return PostGISRepository(database_url=DATABASE_URL)
    return NullSpatialDatabaseRepository()


@lru_cache(maxsize=1)
def get_dataset_service() -> DatasetService:
    return DatasetService(
        dataset_repo=get_dataset_repository(),
        spatial_db_repo=get_spatial_db_repository(),
    )


@lru_cache(maxsize=1)
def get_export_service() -> ExportService:
    return ExportService(artifact_repo=get_artifact_repository())


@lru_cache(maxsize=1)
def get_forest_service() -> ForestPipelineService:
    return ForestPipelineService(
        dataset_repo=get_dataset_repository(),
        artifact_repo=get_artifact_repository(),
        spatial_db_repo=get_spatial_db_repository(),
    )


def reset_dependencies() -> None:
    """Clear cached singletons (useful in tests when overriding env/repositories)."""
    for fn in (
        get_forest_service,
        get_export_service,
        get_dataset_service,
        get_spatial_db_repository,
        get_artifact_repository,
        get_dataset_repository,
    ):
        fn.cache_clear()
