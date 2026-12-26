"""Abstract repository contracts separating data access from business logic."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from app.schemas import DatasetInfo, NearbyTreeRecord, ProcessingRunRecord, SceneBundleResponse


@dataclass(frozen=True)
class ResolvedDataset:
    dataset_id: str
    display_name: str
    path: Path
    source_kind: str  # "builtin" | "upload"


class SpatialDatabaseUnavailableError(RuntimeError):
    """Raised when a PostGIS-only query is invoked without an active PostgreSQL connection."""


class DatasetRepository(ABC):
    """Access contract for raw .las/.laz dataset metadata and storage."""

    @abstractmethod
    def list_datasets(self) -> list[DatasetInfo]:
        raise NotImplementedError

    @abstractmethod
    def resolve(self, dataset_id: str) -> ResolvedDataset:
        raise NotImplementedError

    @abstractmethod
    def save_upload(
        self,
        original_filename: str,
        stream: BinaryIO,
        max_bytes: int,
        min_points: int,
    ) -> DatasetInfo:
        raise NotImplementedError


class ArtifactRepository(ABC):
    """Access contract for digest-isolated bundle caches and standard GIS export files."""

    @abstractmethod
    def get_run_dir(self, dataset_id: str, digest: str) -> Path:
        raise NotImplementedError

    @abstractmethod
    def has_complete_cache(self, dataset_id: str, digest: str) -> bool:
        raise NotImplementedError

    @abstractmethod
    def read_bundle_json(self, dataset_id: str, digest: str) -> str:
        raise NotImplementedError

    @abstractmethod
    def write_bundle_json(self, dataset_id: str, digest: str, json_text: str) -> Path:
        raise NotImplementedError

    @abstractmethod
    def resolve_export_file(
        self,
        dataset_id: str,
        filename: str,
        digest: str | None = None,
    ) -> Path | None:
        raise NotImplementedError


class SpatialDatabaseRepository(ABC):
    """Access contract for optional PostgreSQL/PostGIS spatial persistence & queries."""

    @property
    @abstractmethod
    def enabled(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def initialize(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def close(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def ping(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    def upsert_dataset(self, info: DatasetInfo, source_kind: str, license_note: str = "") -> None:
        raise NotImplementedError

    @abstractmethod
    def save_pipeline_run(
        self,
        bundle: SceneBundleResponse,
        digest: str,
        filename: str,
        source_kind: str,
        file_size_kb: float,
    ) -> None:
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
