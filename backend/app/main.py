"""FastAPI entrypoint for Forest LiDAR GIS 3D Backend."""

from __future__ import annotations

import re
from pathlib import Path
from uuid import uuid4
import laspy
from fastapi import FastAPI, File, HTTPException, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.config import PROCESSED_DATA_DIR, RAW_DATA_DIR
from app.pipeline.lidar_io import InvalidLidarDataError
from app.pipeline.orchestrator import (
    list_available_datasets,
    run_forest_pipeline_json,
)
from app.schemas import DatasetInfo, ProcessRequest, SceneBundleResponse

MAX_UPLOAD_BYTES = 200 * 1024 * 1024  # 200 MB safety cap

app = FastAPI(
    title="Forest LiDAR GIS 3D API",
    description="API xử lý LiDAR rừng, nội suy DTM/DSM/CHM, tách cây LOD0–LOD3 và ước tính sinh khối/Carbon",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/datasets", response_model=list[DatasetInfo])
def get_datasets() -> list[DatasetInfo]:
    return list_available_datasets()


@app.post("/api/process", response_model=SceneBundleResponse)
def process_dataset(req: ProcessRequest) -> Response:
    try:
        json_payload = run_forest_pipeline_json(req)
        return Response(content=json_payload, media_type="application/json")
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except InvalidLidarDataError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Pipeline failed: {exc}") from exc


@app.post("/api/upload", response_model=DatasetInfo)
async def upload_lidar_file(file: UploadFile = File(...)) -> DatasetInfo:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Missing filename")

    orig_path = Path(file.filename)
    ext = orig_path.suffix.lower()
    if ext not in {".las", ".laz"}:
        raise HTTPException(status_code=400, detail="Chỉ hỗ trợ tệp định dạng .las hoặc .laz")

    safe_stem = re.sub(r"[^A-Za-z0-9_-]+", "_", orig_path.stem).strip("_") or "uploaded_lidar"
    dest_name = f"{safe_stem}{ext}"
    dest_path = RAW_DATA_DIR / dest_name
    tmp_path = RAW_DATA_DIR / f".tmp_{uuid4().hex}_{dest_name}"

    total_bytes = 0
    try:
        with tmp_path.open("wb") as out_f:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > MAX_UPLOAD_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail="Dung lượng tệp vượt quá giới hạn tối đa 200 MB.",
                    )
                out_f.write(chunk)

        if total_bytes == 0:
            raise HTTPException(status_code=400, detail="Tệp LiDAR rỗng (0 bytes).")

        # Validate LAS/LAZ header & minimum point count before committing to raw/
        try:
            with laspy.open(str(tmp_path)) as reader:
                pt_count = int(reader.header.point_count)
        except Exception as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Tệp '{file.filename}' không đúng cấu trúc LAS/LAZ hợp lệ: {exc}",
            ) from exc

        if pt_count < 10:
            raise HTTPException(
                status_code=400,
                detail=f"Tệp '{file.filename}' chỉ có {pt_count} điểm (yêu cầu tối thiểu 10 điểm).",
            )

        tmp_path.replace(dest_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)

    size_kb = round(dest_path.stat().st_size / 1024.0, 1)
    return DatasetInfo(
        id=f"custom_{safe_stem}",
        name=f"Uploaded: {dest_name}",
        description="Dữ liệu LiDAR do người dùng tải lên",
        filename=dest_name,
        file_size_kb=size_kb,
    )


def _serve_export_file(target: Path, safe_fn: str) -> FileResponse:
    base_dir = PROCESSED_DATA_DIR.resolve()
    resolved = target.resolve()
    if not resolved.is_relative_to(base_dir) or not resolved.is_file():
        raise HTTPException(status_code=404, detail="Export file not found")

    media_types = {
        ".tif": "image/tiff",
        ".geojson": "application/geo+json",
        ".csv": "text/csv; charset=utf-8",
    }
    media_type = media_types.get(resolved.suffix.lower(), "application/octet-stream")
    return FileResponse(path=str(resolved), filename=safe_fn, media_type=media_type)


@app.get("/api/exports/{dataset_id}/{digest}/{filename}")
def download_export_by_digest(dataset_id: str, digest: str, filename: str) -> FileResponse:
    safe_ds = Path(dataset_id).name
    safe_dig = Path(digest).name
    safe_fn = Path(filename).name
    return _serve_export_file(PROCESSED_DATA_DIR / safe_ds / safe_dig / safe_fn, safe_fn)


@app.get("/api/exports/{dataset_id}/{filename}")
def download_export_legacy(dataset_id: str, filename: str) -> FileResponse:
    safe_ds = Path(dataset_id).name
    safe_fn = Path(filename).name
    return _serve_export_file(PROCESSED_DATA_DIR / safe_ds / safe_fn, safe_fn)
