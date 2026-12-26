"""FastAPI HTTP routes for Forest LiDAR GIS 3D (Layer 1: Presentation)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from fastapi.responses import FileResponse

from app.dependencies import (
    get_dataset_service,
    get_export_service,
    get_forest_service,
)
from app.pipeline.lidar_io import InvalidLidarDataError
from app.repositories.file_dataset_repo import DatasetUploadError
from app.repositories.interfaces import SpatialDatabaseUnavailableError
from app.schemas import (
    DatasetInfo,
    HealthResponse,
    NearbyTreeRecord,
    ProcessingRunRecord,
    ProcessRequest,
    SceneBundleResponse,
)
from app.services.dataset_service import DatasetService
from app.services.export_service import ExportService
from app.services.forest_service import ForestPipelineService

router = APIRouter(prefix="/api", tags=["Forest LiDAR GIS 3D"])


@router.get("/health", response_model=HealthResponse)
def health_check(
    forest_svc: ForestPipelineService = Depends(get_forest_service),
) -> HealthResponse:
    return forest_svc.get_health_status()


@router.get("/datasets", response_model=list[DatasetInfo])
def get_datasets(
    dataset_svc: DatasetService = Depends(get_dataset_service),
) -> list[DatasetInfo]:
    return dataset_svc.list_datasets()


@router.post("/process", response_model=SceneBundleResponse)
def process_dataset(
    req: ProcessRequest,
    forest_svc: ForestPipelineService = Depends(get_forest_service),
) -> Response:
    try:
        json_payload = forest_svc.run_pipeline_json(req)
        return Response(content=json_payload, media_type="application/json")
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidLidarDataError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Pipeline failed: {exc}") from exc


@router.post("/upload", response_model=DatasetInfo)
def upload_lidar_file(
    file: UploadFile = File(...),
    dataset_svc: DatasetService = Depends(get_dataset_service),
) -> DatasetInfo:
    try:
        return dataset_svc.upload_dataset(filename=file.filename, stream=file.file)
    except DatasetUploadError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/exports/{dataset_id}/{digest}/{filename}")
def download_export_by_digest(
    dataset_id: str,
    digest: str,
    filename: str,
    export_svc: ExportService = Depends(get_export_service),
) -> FileResponse:
    result = export_svc.get_export(dataset_id=dataset_id, filename=filename, digest=digest)
    if result is None:
        raise HTTPException(status_code=404, detail="Export file not found")
    path, safe_fn, media_type = result
    return FileResponse(path=str(path), filename=safe_fn, media_type=media_type)


@router.get("/exports/{dataset_id}/{filename}")
def download_export_legacy(
    dataset_id: str,
    filename: str,
    export_svc: ExportService = Depends(get_export_service),
) -> FileResponse:
    result = export_svc.get_export(dataset_id=dataset_id, filename=filename, digest=None)
    if result is None:
        raise HTTPException(status_code=404, detail="Export file not found")
    path, safe_fn, media_type = result
    return FileResponse(path=str(path), filename=safe_fn, media_type=media_type)


@router.get("/runs", response_model=list[ProcessingRunRecord])
def list_processing_runs(
    dataset_id: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=200),
    forest_svc: ForestPipelineService = Depends(get_forest_service),
) -> list[ProcessingRunRecord]:
    try:
        return forest_svc.list_runs(dataset_id=dataset_id, limit=limit)
    except SpatialDatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/trees/nearby", response_model=list[NearbyTreeRecord])
def get_trees_nearby(
    dataset_id: str = Query(...),
    utm_x: float = Query(...),
    utm_y: float = Query(...),
    radius_m: float = Query(default=20.0, ge=0.0, le=500.0),
    digest: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=500),
    forest_svc: ForestPipelineService = Depends(get_forest_service),
) -> list[NearbyTreeRecord]:
    try:
        return forest_svc.find_trees_nearby(
            dataset_id=dataset_id,
            utm_x=utm_x,
            utm_y=utm_y,
            radius_m=radius_m,
            digest=digest,
            limit=limit,
        )
    except SpatialDatabaseUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
