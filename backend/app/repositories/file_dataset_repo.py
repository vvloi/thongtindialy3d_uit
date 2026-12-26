"""File-system implementation of DatasetRepository for raw .las/.laz point clouds."""

from __future__ import annotations

import re
from pathlib import Path
from typing import BinaryIO
from uuid import uuid4
import laspy

from app.config import BUILTIN_DATASETS, RAW_DATA_DIR
from app.repositories.interfaces import DatasetRepository, ResolvedDataset
from app.schemas import DatasetInfo


class DatasetUploadError(ValueError):
    """Raised when an uploaded file fails extension, size, or LAS/LAZ header checks."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


class FileDatasetRepository(DatasetRepository):
    """Stores built-in and uploaded LAS/LAZ files under raw_dir with atomic temp replacement."""

    def __init__(
        self,
        raw_dir: Path = RAW_DATA_DIR,
        builtin_datasets: dict[str, dict[str, str]] = BUILTIN_DATASETS,
    ) -> None:
        self._raw_dir = raw_dir
        self._builtin = builtin_datasets
        self._raw_dir.mkdir(parents=True, exist_ok=True)

    def list_datasets(self) -> list[DatasetInfo]:
        items: list[DatasetInfo] = []
        seen_files: set[str] = set()

        for ds_id, meta in self._builtin.items():
            path = self._raw_dir / meta["filename"]
            if path.exists():
                seen_files.add(path.name)
                items.append(
                    DatasetInfo(
                        id=ds_id,
                        name=meta["name"],
                        description=meta["description"],
                        filename=meta["filename"],
                        file_size_kb=round(path.stat().st_size / 1024.0, 1),
                    )
                )

        for path in sorted(self._raw_dir.glob("*")):
            if path.suffix.lower() in {".las", ".laz"} and path.name not in seen_files:
                items.append(
                    DatasetInfo(
                        id=f"custom_{path.stem}",
                        name=f"Uploaded: {path.name}",
                        description="Dữ liệu LiDAR do người dùng tải lên",
                        filename=path.name,
                        file_size_kb=round(path.stat().st_size / 1024.0, 1),
                    )
                )

        return items

    def resolve(self, dataset_id: str) -> ResolvedDataset:
        if dataset_id in self._builtin:
            meta = self._builtin[dataset_id]
            path = self._raw_dir / meta["filename"]
            if not path.exists():
                raise FileNotFoundError(f"Dataset file not found: {path}")
            return ResolvedDataset(
                dataset_id=dataset_id,
                display_name=meta["name"],
                path=path,
                source_kind="builtin",
            )

        if dataset_id.startswith("custom_"):
            stem = dataset_id[len("custom_") :]
            for ext in (".laz", ".las", ".LAZ", ".LAS"):
                candidate = self._raw_dir / f"{stem}{ext}"
                if candidate.exists():
                    return ResolvedDataset(
                        dataset_id=dataset_id,
                        display_name=f"Uploaded: {candidate.name}",
                        path=candidate,
                        source_kind="upload",
                    )

        raise FileNotFoundError(f"Unknown dataset_id: {dataset_id}")

    def save_upload(
        self,
        original_filename: str,
        stream: BinaryIO,
        max_bytes: int,
        min_points: int,
    ) -> DatasetInfo:
        orig_path = Path(original_filename)
        ext = orig_path.suffix.lower()
        if ext not in {".las", ".laz"}:
            raise DatasetUploadError("Chỉ hỗ trợ tệp định dạng .las hoặc .laz", status_code=400)

        safe_stem = re.sub(r"[^A-Za-z0-9_-]+", "_", orig_path.stem).strip("_") or "uploaded_lidar"
        dest_name = f"{safe_stem}{ext}"
        dest_path = self._raw_dir / dest_name
        tmp_path = self._raw_dir / f".tmp_{uuid4().hex}_{dest_name}"

        total_bytes = 0
        try:
            with tmp_path.open("wb") as out_f:
                while True:
                    chunk = stream.read(1024 * 1024)
                    if not chunk:
                        break
                    total_bytes += len(chunk)
                    if total_bytes > max_bytes:
                        raise DatasetUploadError(
                            f"Dung lượng tệp vượt quá giới hạn tối đa {max_bytes // (1024 * 1024)} MB.",
                            status_code=413,
                        )
                    out_f.write(chunk)

            if total_bytes == 0:
                raise DatasetUploadError("Tệp LiDAR rỗng (0 bytes).", status_code=400)

            try:
                with laspy.open(str(tmp_path)) as reader:
                    pt_count = int(reader.header.point_count)
            except Exception as exc:
                raise DatasetUploadError(
                    f"Tệp '{original_filename}' không đúng cấu trúc LAS/LAZ hợp lệ: {exc}",
                    status_code=400,
                ) from exc

            if pt_count < min_points:
                raise DatasetUploadError(
                    f"Tệp '{original_filename}' chỉ có {pt_count} điểm (yêu cầu tối thiểu {min_points} điểm).",
                    status_code=400,
                )

            tmp_path.replace(dest_path)
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)

        return DatasetInfo(
            id=f"custom_{safe_stem}",
            name=f"Uploaded: {dest_name}",
            description="Dữ liệu LiDAR do người dùng tải lên",
            filename=dest_name,
            file_size_kb=round(dest_path.stat().st_size / 1024.0, 1),
        )
