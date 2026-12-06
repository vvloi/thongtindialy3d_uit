"""Configuration constants and dataset registry for Forest LiDAR GIS 3D."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
SAMPLE_DATA_DIR = BACKEND_DIR / "data" / "raw"
DATA_DIR = Path(os.environ.get("LIDAR_DATA_DIR", str(BACKEND_DIR / "data")))
RAW_DATA_DIR = DATA_DIR / "raw"
PROCESSED_DATA_DIR = DATA_DIR / "processed"

RAW_DATA_DIR.mkdir(parents=True, exist_ok=True)
PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)

BUILTIN_DATASETS: dict[str, dict[str, str]] = {
    "mixed_conifer": {
        "id": "mixed_conifer",
        "name": "Mixed Conifer Forest (Benchmark)",
        "description": "Rừng lá kim hỗn giao với cấu trúc tán tách biệt rõ nét, lý tưởng để kiểm chứng tách cây và LOD0–LOD3.",
        "filename": "MixedConifer.laz",
    },
    "megaplot": {
        "id": "megaplot",
        "name": "Sloped Forest Megaplot",
        "description": "Lô rừng diện tích lớn có địa hình đồi dốc rõ rệt, phù hợp so sánh DTM/DSM/CHM và bản đồ nhiệt sinh khối.",
        "filename": "Megaplot.laz",
    },
}

for dataset in BUILTIN_DATASETS.values():
    sample_path = SAMPLE_DATA_DIR / dataset["filename"]
    target_path = RAW_DATA_DIR / dataset["filename"]
    if not target_path.exists() and sample_path.is_file():
        shutil.copy2(sample_path, target_path)

DEFAULT_CRS_EPSG = "EPSG:32610"
DEFAULT_ABA_CELL_SIZE_M = 10.0
SOR_K_NEIGHBORS = 12
SOR_STD_RATIO = 2.5
