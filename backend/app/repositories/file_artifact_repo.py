"""File-system implementation of ArtifactRepository isolated by SHA-256 parameter digest."""

from __future__ import annotations

from pathlib import Path

from app.config import PROCESSED_DATA_DIR, REQUIRED_EXPORT_FILES
from app.repositories.interfaces import ArtifactRepository


class FileArtifactRepository(ArtifactRepository):
    """Stores bundle.json caches and 6 standard GIS export artifacts under processed/{dataset}/{digest}/."""

    def __init__(
        self,
        processed_dir: Path = PROCESSED_DATA_DIR,
        required_exports: tuple[str, ...] = REQUIRED_EXPORT_FILES,
    ) -> None:
        self._processed_dir = processed_dir
        self._required_exports = required_exports
        self._processed_dir.mkdir(parents=True, exist_ok=True)

    def get_run_dir(self, dataset_id: str, digest: str) -> Path:
        run_dir = self._processed_dir / dataset_id / digest
        run_dir.mkdir(parents=True, exist_ok=True)
        return run_dir

    def has_complete_cache(self, dataset_id: str, digest: str) -> bool:
        run_dir = self._processed_dir / dataset_id / digest
        bundle_path = run_dir / "bundle.json"
        if not bundle_path.exists():
            return False
        return all((run_dir / name).exists() for name in self._required_exports)

    def read_bundle_json(self, dataset_id: str, digest: str) -> str:
        return (self._processed_dir / dataset_id / digest / "bundle.json").read_text(encoding="utf-8")

    def write_bundle_json(self, dataset_id: str, digest: str, json_text: str) -> Path:
        run_dir = self.get_run_dir(dataset_id, digest)
        bundle_path = run_dir / "bundle.json"
        bundle_path.write_text(json_text, encoding="utf-8")
        return bundle_path

    def resolve_export_file(
        self,
        dataset_id: str,
        filename: str,
        digest: str | None = None,
    ) -> Path | None:
        base_dir = self._processed_dir.resolve()
        safe_ds = Path(dataset_id).name
        safe_fn = Path(filename).name
        if digest is not None:
            safe_dig = Path(digest).name
            candidate = self._processed_dir / safe_ds / safe_dig / safe_fn
        else:
            candidate = self._processed_dir / safe_ds / safe_fn

        resolved = candidate.resolve()
        if not resolved.is_relative_to(base_dir) or not resolved.is_file():
            return None
        return resolved
