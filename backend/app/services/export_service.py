"""Export serving service with path-traversal protection and GIS MIME mapping."""

from __future__ import annotations

from pathlib import Path

from app.repositories.interfaces import ArtifactRepository

GIS_MEDIA_TYPES: dict[str, str] = {
    ".tif": "image/tiff",
    ".geojson": "application/geo+json",
    ".csv": "text/csv; charset=utf-8",
}


class ExportService:
    """Resolves digest-isolated GIS export files safely via ArtifactRepository."""

    def __init__(self, artifact_repo: ArtifactRepository) -> None:
        self._artifact_repo = artifact_repo

    def get_export(
        self,
        dataset_id: str,
        filename: str,
        digest: str | None = None,
    ) -> tuple[Path, str, str] | None:
        safe_fn = Path(filename).name
        resolved = self._artifact_repo.resolve_export_file(
            dataset_id=dataset_id,
            filename=safe_fn,
            digest=digest,
        )
        if resolved is None:
            return None
        media_type = GIS_MEDIA_TYPES.get(resolved.suffix.lower(), "application/octet-stream")
        return resolved, safe_fn, media_type
