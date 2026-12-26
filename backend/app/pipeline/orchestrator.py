"""Backward-compatible facade forwarding to the 3-layer Service/Repository architecture."""

from __future__ import annotations

from pathlib import Path

from app.dependencies import get_dataset_service, get_forest_service
from app.schemas import DatasetInfo, ProcessRequest, SceneBundleResponse


def list_available_datasets() -> list[DatasetInfo]:
    return get_dataset_service().list_datasets()


def resolve_dataset_path(dataset_id: str) -> tuple[Path, str]:
    ds = get_dataset_service().resolve_dataset(dataset_id)
    return ds.path, ds.display_name


def run_forest_pipeline(req: ProcessRequest) -> SceneBundleResponse:
    return get_forest_service().run_pipeline(req)


def run_forest_pipeline_json(req: ProcessRequest) -> str:
    return get_forest_service().run_pipeline_json(req)
