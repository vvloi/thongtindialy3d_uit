"""Download open benchmark forest LiDAR (.laz) datasets for Forest LiDAR GIS 3D."""

from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

RAW_DIR = Path(__file__).resolve().parents[1] / "data" / "raw"

DATASETS = {
    "MixedConifer.laz": {
        "url": "https://raw.githubusercontent.com/r-lidar/lidR/master/inst/extdata/MixedConifer.laz",
        "min_bytes": 100_000,
        "description": "Mixed conifer forest plot with well-separated crowns (lidR benchmark)",
    },
    "Megaplot.laz": {
        "url": "https://raw.githubusercontent.com/r-lidar/lidR/master/inst/extdata/Megaplot.laz",
        "min_bytes": 100_000,
        "description": "Larger sloped forest megaplot ideal for DTM/DSM/CHM and ABA biomass mapping",
    },
}


def download_all(force: bool = False) -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    for filename, meta in DATASETS.items():
        dest = RAW_DIR / filename
        if dest.exists() and not force and dest.stat().st_size >= meta["min_bytes"]:
            print(f"[SKIP] {filename} already exists ({dest.stat().st_size:,} bytes)")
            continue
        print(f"[DOWNLOAD] Fetching {filename} from {meta['url']} ...")
        req = urllib.request.Request(
            meta["url"],
            headers={"User-Agent": "Forest-LiDAR-GIS3D/1.0"},
        )
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = resp.read()
        if len(data) < meta["min_bytes"]:
            raise RuntimeError(
                f"Downloaded {filename} is unexpectedly small ({len(data)} bytes)"
            )
        dest.write_bytes(data)
        print(f"[OK] Saved {dest} ({len(data):,} bytes)")


if __name__ == "__main__":
    force_flag = "--force" in sys.argv
    download_all(force=force_flag)
