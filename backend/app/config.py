"""Configuration constants and runtime settings for Forest LiDAR GIS 3D (DB-only PostGIS)."""

from __future__ import annotations

import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
try:
    from dotenv import load_dotenv

    load_dotenv(BACKEND_DIR / ".env", override=False)
except ImportError:
    pass

# Read-only seed directory containing built-in r-lidar/lidR sample LAZ files (GPL-3)
# used ONLY once to seed empty `datasets` table on startup (never used as runtime store).
BUILTIN_SEED_DIR = BACKEND_DIR / "data" / "raw"
POSTGIS_SCHEMA_PATH = BACKEND_DIR / "db" / "init_postgis.sql"

DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
POSTGIS_AUTO_INIT = os.environ.get("POSTGIS_AUTO_INIT", "true").strip().lower() in {
    "1",
    "true",
    "yes",
}
POSTGIS_AUTO_SEED = os.environ.get("POSTGIS_AUTO_SEED", "true").strip().lower() in {
    "1",
    "true",
    "yes",
}
POSTGIS_POOL_MIN = int(os.environ.get("POSTGIS_POOL_MIN", "1"))
POSTGIS_POOL_MAX = int(os.environ.get("POSTGIS_POOL_MAX", "2"))

# 50 MB upload safety cap suited for PostgreSQL BYTEA storage
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MIN_LIDAR_POINTS = 10

BUILTIN_DATASETS: dict[str, dict[str, str]] = {
    "mixed_conifer": {
        "id": "mixed_conifer",
        "name": "Mixed Conifer Forest (Benchmark)",
        "description": "Rừng lá kim hỗn giao từ gói r-lidar/lidR (GPL-3), phù hợp kiểm chứng tách cây và LOD0–LOD3.",
        "filename": "MixedConifer.laz",
        "license_note": "r-lidar/lidR sample (GPL-3)",
    },
    "megaplot": {
        "id": "megaplot",
        "name": "Sloped Forest Megaplot",
        "description": "Lô rừng diện tích lớn từ gói r-lidar/lidR (GPL-3), phù hợp so sánh DTM/DSM/CHM và bản đồ nhiệt sinh khối.",
        "filename": "Megaplot.laz",
        "license_note": "r-lidar/lidR sample (GPL-3)",
    },
}

ALLOWED_EXPORT_FILES: dict[str, str] = {
    "dtm.tif": "image/tiff",
    "dsm.tif": "image/tiff",
    "chm.tif": "image/tiff",
    "trees_lod0.geojson": "application/geo+json",
    "biomass_grid.geojson": "application/geo+json",
    "forest_inventory.csv": "text/csv; charset=utf-8",
}

DEFAULT_CRS_EPSG = "EPSG:32610"
DEFAULT_ABA_CELL_SIZE_M = 10.0
SOR_K_NEIGHBORS = 12
SOR_STD_RATIO = 2.5
