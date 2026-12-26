"""In-memory standard GIS format exporters: GeoTIFF (.tif), GeoJSON (.geojson), and CSV."""

from __future__ import annotations

import csv
import io
import json
import numpy as np
from affine import Affine
from rasterio.crs import CRS
from rasterio.io import MemoryFile

from app.config import ALLOWED_EXPORT_FILES, DEFAULT_CRS_EPSG
from app.pipeline.surface_models import SurfaceModels
from app.schemas import BiomassGrid, ExportFiles, TreeFeature


def _resolve_crs(epsg: str) -> CRS:
    try:
        return CRS.from_string(epsg)
    except Exception:
        return CRS.from_string(DEFAULT_CRS_EPSG)


def _encode_geotiff_bytes(
    grid_2d: np.ndarray,
    x_min_utm: float,
    y_min_utm: float,
    grid_res: float,
    crs: CRS,
) -> bytes:
    """Serialize a North-up float32 LZW GeoTIFF into memory bytes with exact cell-center geotransform."""
    ny, nx = grid_2d.shape
    west = x_min_utm - 0.5 * grid_res
    north = y_min_utm + (ny - 0.5) * grid_res
    transform = Affine(grid_res, 0.0, west, 0.0, -grid_res, north)
    data = np.flipud(grid_2d.astype(np.float32))

    with MemoryFile() as memfile:
        with memfile.open(
            driver="GTiff",
            height=ny,
            width=nx,
            count=1,
            dtype="float32",
            crs=crs,
            transform=transform,
            nodata=-9999.0,
            compress="lzw",
        ) as dst:
            dst.write(data, 1)
        return memfile.read()


def export_gis_artifacts_bytes(
    surfaces: SurfaceModels,
    trees: list[TreeFeature],
    biomass_grid: BiomassGrid,
    x_center: float,
    y_center: float,
    z_base_utm: float,
    epsg: str,
    export_prefix: str = "",
) -> tuple[ExportFiles, dict[str, tuple[str, bytes]]]:
    """Generate 6 standard GIS artifacts entirely in memory for PostgreSQL BYTEA storage."""
    crs = _resolve_crs(epsg)
    x_min_utm = x_center + surfaces.x_min
    y_min_utm = y_center + surfaces.y_min

    dtm_bytes = _encode_geotiff_bytes(
        surfaces.dtm + z_base_utm, x_min_utm, y_min_utm, surfaces.grid_res, crs
    )
    dsm_bytes = _encode_geotiff_bytes(
        surfaces.dsm + z_base_utm, x_min_utm, y_min_utm, surfaces.grid_res, crs
    )
    chm_bytes = _encode_geotiff_bytes(
        surfaces.chm, x_min_utm, y_min_utm, surfaces.grid_res, crs
    )

    tree_features = []
    for t in trees:
        ring = [[round(px + x_center, 3), round(py + y_center, 3)] for px, py in t.lod.lod0_polygon]
        if ring and ring[0] != ring[-1]:
            ring.append(ring[0])
        tree_features.append(
            {
                "type": "Feature",
                "geometry": {"type": "Polygon", "coordinates": [ring]},
                "properties": {
                    "tree_id": t.tree_id,
                    "utm_x": round(t.x + x_center, 3),
                    "utm_y": round(t.y + y_center, 3),
                    "ground_z_m": round(t.z_base + z_base_utm, 2),
                    "height_m": t.height_m,
                    "crown_base_m": t.crown_base_m,
                    "crown_area_m2": t.crown_area_m2,
                    "crown_diameter_m": t.crown_diameter_m,
                    "crown_volume_m3": t.crown_volume_m3,
                    "dbh_cm": t.dbh_cm,
                    "agb_kg": t.agb_kg,
                    "carbon_kg": t.carbon_kg,
                    "co2e_kg": t.co2e_kg,
                    "point_count": t.point_count,
                },
            }
        )
    trees_geojson_bytes = json.dumps(
        {
            "type": "FeatureCollection",
            "name": "trees_lod0",
            "crs": {"type": "name", "properties": {"name": epsg}},
            "features": tree_features,
        },
        ensure_ascii=False,
    ).encode("utf-8")

    half_cell = 0.5 * biomass_grid.cell_size
    grid_features = []
    for c in biomass_grid.cells:
        cx = c.x_center + x_center
        cy = c.y_center + y_center
        ring = [
            [round(cx - half_cell, 3), round(cy - half_cell, 3)],
            [round(cx + half_cell, 3), round(cy - half_cell, 3)],
            [round(cx + half_cell, 3), round(cy + half_cell, 3)],
            [round(cx - half_cell, 3), round(cy + half_cell, 3)],
            [round(cx - half_cell, 3), round(cy - half_cell, 3)],
        ]
        grid_features.append(
            {
                "type": "Feature",
                "geometry": {"type": "Polygon", "coordinates": [ring]},
                "properties": {
                    "ix": c.ix,
                    "iy": c.iy,
                    "agb_ton_ha": c.agb_ton_ha,
                    "chm_p95": c.chm_p95,
                    "canopy_cover_pct": c.canopy_cover_pct,
                    "tree_count": c.tree_count,
                },
            }
        )
    grid_geojson_bytes = json.dumps(
        {
            "type": "FeatureCollection",
            "name": "biomass_grid_aba",
            "crs": {"type": "name", "properties": {"name": epsg}},
            "features": grid_features,
        },
        ensure_ascii=False,
    ).encode("utf-8")

    csv_buf = io.StringIO()
    writer = csv.writer(csv_buf)
    writer.writerow(
        [
            "tree_id",
            "utm_x",
            "utm_y",
            "ground_elevation_m",
            "height_m",
            "crown_base_m",
            "crown_area_m2",
            "crown_diameter_m",
            "crown_volume_m3",
            "dbh_cm",
            "agb_kg",
            "carbon_kg",
            "co2e_kg",
            "point_count",
        ]
    )
    for t in trees:
        writer.writerow(
            [
                t.tree_id,
                round(t.x + x_center, 3),
                round(t.y + y_center, 3),
                round(t.z_base + z_base_utm, 2),
                t.height_m,
                t.crown_base_m,
                t.crown_area_m2,
                t.crown_diameter_m,
                t.crown_volume_m3,
                t.dbh_cm,
                t.agb_kg,
                t.carbon_kg,
                t.co2e_kg,
                t.point_count,
            ]
        )
    csv_bytes = csv_buf.getvalue().encode("utf-8")

    blobs: dict[str, tuple[str, bytes]] = {
        "dtm.tif": (ALLOWED_EXPORT_FILES["dtm.tif"], dtm_bytes),
        "dsm.tif": (ALLOWED_EXPORT_FILES["dsm.tif"], dsm_bytes),
        "chm.tif": (ALLOWED_EXPORT_FILES["chm.tif"], chm_bytes),
        "trees_lod0.geojson": (ALLOWED_EXPORT_FILES["trees_lod0.geojson"], trees_geojson_bytes),
        "biomass_grid.geojson": (ALLOWED_EXPORT_FILES["biomass_grid.geojson"], grid_geojson_bytes),
        "forest_inventory.csv": (ALLOWED_EXPORT_FILES["forest_inventory.csv"], csv_bytes),
    }
    exports = ExportFiles(
        dtm_tif=f"{export_prefix}dtm.tif",
        dsm_tif=f"{export_prefix}dsm.tif",
        chm_tif=f"{export_prefix}chm.tif",
        trees_geojson=f"{export_prefix}trees_lod0.geojson",
        biomass_grid_geojson=f"{export_prefix}biomass_grid.geojson",
        inventory_csv=f"{export_prefix}forest_inventory.csv",
    )
    return exports, blobs
