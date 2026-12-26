"""Dataset business logic: catalog listing, lookup, and validated upload orchestration."""

from __future__ import annotations

from typing import BinaryIO

from app.config import MAX_UPLOAD_BYTES, MIN_LIDAR_POINTS
from app.repositories.file_dataset_repo import DatasetUploadError
from app.repositories.interfaces import DatasetRepository, ResolvedDataset, SpatialDatabaseRepository
from app.schemas import DatasetInfo


class DatasetService:
    """Coordinates dataset validation, raw file storage, and optional DB catalog sync."""

    def __init__(
        self,
        dataset_repo: DatasetRepository,
        spatial_db_repo: SpatialDatabaseRepository,
        max_upload_bytes: int = MAX_UPLOAD_BYTES,
        min_points: int = MIN_LIDAR_POINTS,
    ) -> None:
        self._dataset_repo = dataset_repo
        self._spatial_db_repo = spatial_db_repo
        self._max_upload_bytes = max_upload_bytes
        self._min_points = min_points

    def list_datasets(self) -> list[DatasetInfo]:
        return self._dataset_repo.list_datasets()

    def resolve_dataset(self, dataset_id: str) -> ResolvedDataset:
        return self._dataset_repo.resolve(dataset_id)

    def upload_dataset(self, filename: str | None, stream: BinaryIO) -> DatasetInfo:
        if not filename:
            raise DatasetUploadError("Missing filename", status_code=400)
        info = self._dataset_repo.save_upload(
            original_filename=filename,
            stream=stream,
            max_bytes=self._max_upload_bytes,
            min_points=self._min_points,
        )
        if self._spatial_db_repo.enabled:
            try:
                self._spatial_db_repo.upsert_dataset(
                    info=info,
                    source_kind="upload",
                    license_note="User uploaded",
                )
            except Exception:
                # Raw file is already safely persisted; DB sync is best-effort unless required
                pass
        return info
