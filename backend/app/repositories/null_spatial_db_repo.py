"""No-op fallback SpatialDatabaseRepository used when DATABASE_URL is not configured."""

from __future__ import annotations

from app.repositories.interfaces import (
    SpatialDatabaseRepository,
    SpatialDatabaseUnavailableError,
)
from app.schemas import DatasetInfo, NearbyTreeRecord, ProcessingRunRecord, SceneBundleResponse


class NullSpatialDatabaseRepository(SpatialDatabaseRepository):
    """Graceful fallback keeping the backend 100% functional on File Store alone."""

    @property
    def enabled(self) -> bool:
        return False

    def initialize(self) -> None:
        return None

    def close(self) -> None:
        return None

    def ping(self) -> bool:
        return False

    def upsert_dataset(self, info: DatasetInfo, source_kind: str, license_note: str = "") -> None:
        return None

    def save_pipeline_run(
        self,
        bundle: SceneBundleResponse,
        digest: str,
        filename: str,
        source_kind: str,
        file_size_kb: float,
    ) -> None:
        return None

    def list_runs(self, dataset_id: str | None = None, limit: int = 20) -> list[ProcessingRunRecord]:
        raise SpatialDatabaseUnavailableError(
            "Chưa cấu hình DATABASE_URL cho PostgreSQL/PostGIS; hệ thống đang chạy ở chế độ file_store."
        )

    def find_trees_nearby(
        self,
        dataset_id: str,
        utm_x: float,
        utm_y: float,
        radius_m: float,
        digest: str | None = None,
        limit: int = 50,
    ) -> list[NearbyTreeRecord]:
        raise SpatialDatabaseUnavailableError(
            "Truy vấn ST_DWithin yêu cầu PostgreSQL/PostGIS; hãy đặt DATABASE_URL và chạy docker compose."
        )
