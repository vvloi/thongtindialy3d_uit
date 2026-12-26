"""Configuration constants and runtime settings for Forest LiDAR GIS 3D."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
try:
    from dotenv import load_dotenv

    load_dotenv(BACKEND_DIR / ".env", override=False)
except ImportError:
    pass

SAMPLE_DATA_DIR = BACKEND_DIR / "data" / "raw"
DATA_DIR = Path(os.environ.get("LIDAR_DATA_DIR", str(BACKEND_DIR / "data")))
RAW_DATA_DIR = DATA_DIR / "raw"
PROCESSED_DATA_DIR = DATA_DIR / "processed"
POSTGIS_SCHEMA_PATH = BACKEND_DIR / "db" / "init_postgis.sql"

RAW_DATA_DIR.mkdir(parents=True, exist_ok=True)
PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)

# Optional PostgreSQL/PostGIS settings (empty DATABASE_URL falls back cleanly to File Store)
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
POSTGIS_AUTO_INIT = os.environ.get("POSTGIS_AUTO_INIT", "true").strip().lower() in {
    "1",
    "true",
    "yes",
}
POSTGIS_REQUIRED = os.environ.get("POSTGIS_REQUIRED", "false").strip().lower() in {
    "1",
    "true",
    "yes",
}
POSTGIS_POOL_MIN = int(os.environ.get("POSTGIS_POOL_MIN", "1"))
POSTGIS_POOL_MAX = int(os.environ.get("POSTGIS_POOL_MAX", "4"))

MAX_UPLOAD_BYTES = 200 * 1024 * 1024  # 200 MB safety cap
MIN_LIDAR_POINTS = 10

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
        "description": "Lô rừng diện tích lớn từ gói r-lidar/lidR (GPL-3), phù hợp so sánh DTM/DSM/CHM và bản đồ nhiệt sinh khối.",
        "filename": "Megaplot.laz",
    },
}

REQUIRED_EXPORT_FILES: tuple[str, ...] = (
    "dtm.tif",
    "dsm.tif",
    "chm.tif",
    "trees_lod0.geojson",
    "biomass_grid.geojson",
    "forest_inventory.csv",
)

for dataset in BUILTIN_DATASETS.values():
    sample_path = SAMPLE_DATA_DIR / dataset["filename"]
    target_path = RAW_DATA_DIR / dataset["filename"]
    if not target_path.exists() and sample_path.is_file():
        shutil.copy2(sample_path, target_path)

DEFAULT_CRS_EPSG = "EPSG:32610"
DEFAULT_ABA_CELL_SIZE_M = 10.0
SOR_K_NEIGHBORS = 12
SOR_STD_RATIO = 2.5
