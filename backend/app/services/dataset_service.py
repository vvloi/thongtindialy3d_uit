"""Dataset business logic: listing, lookup, and in-memory validation before DB persistence."""

from __future__ import annotations

import hashlib
import io
import re
from pathlib import Path
from typing import BinaryIO
import laspy

from app.config import MAX_UPLOAD_BYTES, MIN_LIDAR_POINTS
from app.repositories.interfaces import (
    DatasetMeta,
    DatasetUploadError,
    ForestDatabaseRepository,
)
from app.schemas import DatasetInfo


class DatasetService:
    """Validates LAS/LAZ uploads in memory and persists them exclusively in PostgreSQL."""

    def __init__(
        self,
        db_repo: ForestDatabaseRepository,
        max_upload_bytes: int = MAX_UPLOAD_BYTES,
        min_points: int = MIN_LIDAR_POINTS,
    ) -> None:
        self._db_repo = db_repo
        self._max_upload_bytes = max_upload_bytes
        self._min_points = min_points

    def list_datasets(self) -> list[DatasetInfo]:
        return self._db_repo.list_datasets()

    def get_dataset_meta(self, dataset_id: str) -> DatasetMeta:
        return self._db_repo.get_dataset_meta(dataset_id)

    def upload_dataset(self, filename: str | None, stream: BinaryIO) -> DatasetInfo:
        if not filename:
            raise DatasetUploadError("Missing filename", status_code=400)

        orig_path = Path(filename)
        ext = orig_path.suffix.lower()
        if ext not in {".las", ".laz"}:
            raise DatasetUploadError("Chỉ hỗ trợ tệp định dạng .las hoặc .laz", status_code=400)

        chunks: list[bytes] = []
        total_bytes = 0
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                break
            total_bytes += len(chunk)
            if total_bytes > self._max_upload_bytes:
                raise DatasetUploadError(
                    f"Dung lượng tệp vượt quá giới hạn tối đa {self._max_upload_bytes // (1024 * 1024)} MB.",
                    status_code=413,
                )
            chunks.append(chunk)

        if total_bytes == 0:
            raise DatasetUploadError("Tệp LiDAR rỗng (0 bytes).", status_code=400)

        raw_bytes = b"".join(chunks)
        try:
            with laspy.open(io.BytesIO(raw_bytes)) as reader:
                pt_count = int(reader.header.point_count)
        except Exception as exc:
            raise DatasetUploadError(
                f"Tệp '{filename}' không đúng cấu trúc LAS/LAZ hợp lệ: {exc}",
                status_code=400,
            ) from exc

        if pt_count < self._min_points:
            raise DatasetUploadError(
                f"Tệp '{filename}' chỉ có {pt_count} điểm (yêu cầu tối thiểu {self._min_points} điểm).",
                status_code=400,
            )

        safe_stem = re.sub(r"[^A-Za-z0-9_-]+", "_", orig_path.stem).strip("_") or "uploaded_lidar"
        dest_name = f"{safe_stem}{ext}"
        content_sha256 = hashlib.sha256(raw_bytes).hexdigest()[:16]
        info = DatasetInfo(
            id=f"custom_{safe_stem}",
            name=f"Uploaded: {dest_name}",
            description="Dữ liệu LiDAR do người dùng tải lên (lưu trực tiếp trong PostgreSQL)",
            filename=dest_name,
            file_size_kb=round(len(raw_bytes) / 1024.0, 1),
        )
        return self._db_repo.save_uploaded_dataset(info, raw_bytes, content_sha256)
