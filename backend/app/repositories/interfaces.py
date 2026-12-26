"""Unified Layer 3 repository contract for DB-only PostgreSQL/PostGIS storage."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from app.schemas import DatasetInfo, NearbyTreeRecord, ProcessingRunRecord, SceneBundleResponse


class DatasetUploadError(ValueError):
    """Raised when an uploaded LAS/LAZ payload fails extension, size, or header validation."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


class DatabaseNotConfiguredError(RuntimeError):
    """Raised when DATABASE_URL is missing or PostgreSQL/PostGIS is unavailable."""


@dataclass(frozen=True)
class DatasetMeta:
    dataset_id: str
    display_name: str
    filename: str
    description: str
    source_kind: str  # "builtin" | "upload"
    file_size_kb: float
    content_sha256: str


@dataclass(frozen=True)
class ExportArtifactBlob:
    filename: str
    media_type: str
    content: bytes


class ForestDatabaseRepository(ABC):
    """Single persistence contract storing raw LAZ, bundle cache, exports, and PostGIS geometries."""

    @abstractmethod
    def initialize(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def seed_builtin_datasets(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def close(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def ping(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def list_datasets(self) -> list[DatasetInfo]:
        raise NotImplementedError

    @abstractmethod
    def get_dataset_meta(self, dataset_id: str) -> DatasetMeta:
        raise NotImplementedError

    @abstractmethod
    def get_dataset_raw_bytes(self, dataset_id: str) -> bytes:
        raise NotImplementedError

    @abstractmethod
    def save_uploaded_dataset(
        self,
        info: DatasetInfo,
        raw_bytes: bytes,
        content_sha256: str,
    ) -> DatasetInfo:
        raise NotImplementedError

    @abstractmethod
    def get_bundle_gz(self, dataset_id: str, digest: str) -> bytes | None:
        raise NotImplementedError

    @abstractmethod
    def save_pipeline_run(
        self,
        meta: DatasetMeta,
        bundle: SceneBundleResponse,
        digest: str,
        bundle_gz: bytes,
        export_blobs: dict[str, tuple[str, bytes]],
    ) -> None:
        raise NotImplementedError

    @abstractmethod
    def get_export_artifact(
        self,
        dataset_id: str,
        digest: str,
        filename: str,
    ) -> ExportArtifactBlob | None:
        raise NotImplementedError

    @abstractmethod
    def list_runs(self, dataset_id: str | None = None, limit: int = 20) -> list[ProcessingRunRecord]:
        raise NotImplementedError

    @abstractmethod
    def find_trees_nearby(
        self,
        dataset_id: str,
        utm_x: float,
        utm_y: float,
        radius_m: float,
        digest: str | None = None,
        limit: int = 50,
    ) -> list[NearbyTreeRecord]:
        raise NotImplementedError
