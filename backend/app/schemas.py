"""Pydantic API schemas aligned 1:1 with the Frontend TypeScript contracts."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


class DatasetInfo(BaseModel):
    id: str
    name: str
    description: str
    filename: str
    file_size_kb: float


class ProcessRequest(BaseModel):
    dataset_id: str = "mixed_conifer"
    grid_res: float = Field(default=0.5, ge=0.25, le=2.0)
    min_tree_height: float = Field(default=2.0, ge=0.5, le=15.0)
    biome: Literal["conifer", "tropical"] = "conifer"
    wood_density: float = Field(default=0.45, ge=0.2, le=1.2)
    max_render_points: int = Field(default=80000, ge=1000, le=300000)
    force_recompute: bool = False


class OriginUTM(BaseModel):
    x_center: float
    y_center: float
    z_base: float
    epsg: str


class BoundsLocal(BaseModel):
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    z_min: float
    z_max: float


class SceneMetadata(BaseModel):
    dataset_id: str
    dataset_name: str
    origin_utm: OriginUTM
    bounds_local: BoundsLocal
    point_count_raw: int
    point_count_clean: int
    point_count_render: int
    area_ha: float
    processing_time_ms: float
    params: ProcessRequest


class StandSummary(BaseModel):
    tree_count: int
    stem_density_per_ha: float
    mean_height_m: float
    max_height_m: float
    loreys_height_m: float
    mean_dbh_cm: float
    canopy_cover_pct: float
    total_agb_kg: float
    agb_ton_per_ha: float
    aba_agb_ton_per_ha: float
    total_carbon_ton: float
    carbon_ton_per_ha: float
    total_co2e_ton: float


class SurfacesData(BaseModel):
    nx: int
    ny: int
    grid_res: float
    x_min: float
    y_min: float
    dtm: list[float]
    dsm: list[float]
    chm: list[float]


class PointCloudData(BaseModel):
    count: int
    positions: list[float]
    z_norm: list[float]
    classification: list[int]
    intensity: list[float]
    tree_ids: list[int]


class Lod2Params(BaseModel):
    trunk_radius: float
    crown_base_m: float
    crown_radius: float
    crown_shape: Literal["cone", "ellipsoid"]


class Lod3Mesh(BaseModel):
    vertices: list[float]
    faces: list[int]


class TreeLodGeometry(BaseModel):
    lod0_polygon: list[list[float]]
    lod2_params: Lod2Params
    lod3_mesh: Lod3Mesh


class TreeFeature(BaseModel):
    tree_id: int
    x: float
    y: float
    z_base: float
    top_z: float
    height_m: float
    crown_base_m: float
    crown_area_m2: float
    crown_diameter_m: float
    crown_volume_m3: float
    dbh_cm: float
    agb_kg: float
    carbon_kg: float
    co2e_kg: float
    point_count: int
    lod: TreeLodGeometry


class BiomassGridCell(BaseModel):
    ix: int
    iy: int
    x_center: float
    y_center: float
    agb_ton_ha: float
    chm_p95: float
    canopy_cover_pct: float
    tree_count: int


class BiomassGrid(BaseModel):
    cell_size: float
    nx: int
    ny: int
    x_min: float
    y_min: float
    cells: list[BiomassGridCell]


class ExportFiles(BaseModel):
    dtm_tif: str
    dsm_tif: str
    chm_tif: str
    trees_geojson: str
    biomass_grid_geojson: str
    inventory_csv: str


class SceneBundleResponse(BaseModel):
    metadata: SceneMetadata
    stand_summary: StandSummary
    surfaces: SurfacesData
    point_cloud: PointCloudData
    trees: list[TreeFeature]
    biomass_grid: BiomassGrid
    exports: ExportFiles


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    storage_mode: Literal["file_store", "postgis+file_store"] = "file_store"
    database_connected: bool = False


class ProcessingRunRecord(BaseModel):
    dataset_id: str
    digest: str
    grid_res: float
    min_tree_height: float
    biome: str
    wood_density: float
    tree_count: int
    agb_ton_per_ha: float
    aba_agb_ton_per_ha: float
    total_carbon_ton: float
    processing_time_ms: float
    epsg: str
    created_at: str


class NearbyTreeRecord(BaseModel):
    dataset_id: str
    digest: str
    tree_id: int
    utm_x: float
    utm_y: float
    height_m: float
    crown_diameter_m: float
    dbh_cm: float
    agb_kg: float
    carbon_kg: float
    distance_m: float
