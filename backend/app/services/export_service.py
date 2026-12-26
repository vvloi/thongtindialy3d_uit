"""Export serving service reading GIS artifacts strictly from PostgreSQL BYTEA."""

from __future__ import annotations

from app.config import ALLOWED_EXPORT_FILES
from app.repositories.interfaces import ExportArtifactBlob, ForestDatabaseRepository


class ExportService:
    """Serves allowlisted GIS export blobs directly from the `export_artifacts` DB table."""

    def __init__(self, db_repo: ForestDatabaseRepository) -> None:
        self._db_repo = db_repo

    def get_export(
        self,
        dataset_id: str,
        digest: str,
        filename: str,
    ) -> ExportArtifactBlob | None:
        if filename not in ALLOWED_EXPORT_FILES:
            return None
        return self._db_repo.get_export_artifact(
            dataset_id=dataset_id,
            digest=digest,
            filename=filename,
        )
