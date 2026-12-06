"""End-to-end LiDAR Forest GIS 3D pipeline orchestrator with deterministic caching."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
import numpy as np

from app.config import BUILTIN_DATASETS, PROCESSED_DATA_DIR, RAW_DATA_DIR
from app.schemas import (
    BoundsLocal,
    DatasetInfo,
    OriginUTM,
    PointCloudData,
    ProcessRequest,
    SceneBundleResponse,
    SceneMetadata,
    SurfacesData,
    TreeFeature,
)
from app.pipeline.biomass_estimator import estimate_forest_biomass
from app.pipeline.gis_exporter import export_gis_artifacts
from app.pipeline.lidar_io import load_and_clean_lidar
from app.pipeline.lod_builder import generate_tree_lods
from app.pipeline.surface_models import build_dtm_dsm_chm
from app.pipeline.tree_segmentation import segment_individual_trees


def list_available_datasets() -> list[DatasetInfo]:
    """Return built-in benchmark datasets plus any user-uploaded .las/.laz files."""
    items: list[DatasetInfo] = []
    seen_files: set[str] = set()

    for ds_id, meta in BUILTIN_DATASETS.items():
        path = RAW_DATA_DIR / meta["filename"]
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

    for path in sorted(RAW_DATA_DIR.glob("*")):
        if path.suffix.lower() in {".las", ".laz"} and path.name not in seen_files:
            ds_id = f"custom_{path.stem}"
            items.append(
                DatasetInfo(
                    id=ds_id,
                    name=f"Uploaded: {path.name}",
                    description="Dữ liệu LiDAR do người dùng tải lên",
                    filename=path.name,
                    file_size_kb=round(path.stat().st_size / 1024.0, 1),
                )
            )

    return items


def resolve_dataset_path(dataset_id: str) -> tuple[Path, str]:
    """Resolve dataset_id to a local .las/.laz file path and display name."""
    if dataset_id in BUILTIN_DATASETS:
        meta = BUILTIN_DATASETS[dataset_id]
        path = RAW_DATA_DIR / meta["filename"]
        if not path.exists():
            raise FileNotFoundError(f"Dataset file not found: {path}")
        return path, meta["name"]

    if dataset_id.startswith("custom_"):
        stem = dataset_id[len("custom_") :]
        for ext in (".laz", ".las", ".LAZ", ".LAS"):
            candidate = RAW_DATA_DIR / f"{stem}{ext}"
            if candidate.exists():
                return candidate, f"Uploaded: {candidate.name}"

    raise FileNotFoundError(f"Unknown dataset_id: {dataset_id}")


def _compute_cache_digest(dataset_id: str, las_path: Path, req: ProcessRequest) -> str:
    stat = las_path.stat()
    payload = (
        f"{dataset_id}|{stat.st_size}|{stat.st_mtime_ns}|"
        f"{req.grid_res}|{req.min_tree_height}|{req.biome}|"
        f"{req.wood_density}|{req.max_render_points}"
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def run_forest_pipeline(req: ProcessRequest) -> SceneBundleResponse:
    """Execute the full LiDAR -> DTM/DSM/CHM -> ITD -> LOD0..3 -> Biomass pipeline."""
    las_path, dataset_name = resolve_dataset_path(req.dataset_id)
    digest = _compute_cache_digest(req.dataset_id, las_path, req)
    out_dir = PROCESSED_DATA_DIR / req.dataset_id / digest
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_path = out_dir / "bundle.json"

    if not req.force_recompute and cache_path.exists():
        # Ensure standard GIS exports still exist alongside cache inside digest folder
        expected = ["dtm.tif", "dsm.tif", "chm.tif", "trees_lod0.geojson", "biomass_grid.geojson", "forest_inventory.csv"]
        if all((out_dir / f).exists() for f in expected):
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            return SceneBundleResponse.model_validate(cached)

    t0 = time.perf_counter()

    # 1. Load & clean LiDAR point cloud
    cloud = load_and_clean_lidar(las_path)

    # 2. Interpolate DTM, Pit-free DSM, CHM & normalize point heights
    surfaces = build_dtm_dsm_chm(
        cloud.xyz_local,
        cloud.classification,
        grid_res=req.grid_res,
    )
    z_base_utm = cloud.z_ref + surfaces.dtm_min_shift

    # 3. Individual Tree Detection & Crown Segmentation
    seg = segment_individual_trees(
        cloud.xyz_local,
        surfaces,
        min_tree_height=req.min_tree_height,
    )

    # 4. Biomass, Carbon & CO2e Estimation (Individual Tree + 10m ABA Grid)
    biomass_out = estimate_forest_biomass(
        seg.trees,
        surfaces,
        cloud.xyz_local,
        biome=req.biome,
        wood_density=req.wood_density,
    )
    dbh_map = {tid: m.dbh_cm for tid, m in biomass_out.tree_metrics.items()}

    # 5. Build LOD0..LOD3 geometries for each segmented tree
    lods_by_tree = generate_tree_lods(
        seg.trees,
        cloud.xyz_local,
        surfaces.z_norm,
        dbh_map=dbh_map,
        biome=req.biome,
    )

    tree_features: list[TreeFeature] = []
    for st in seg.trees:
        bm = biomass_out.tree_metrics[st.tree_id]
        lod = lods_by_tree[st.tree_id]
        tree_features.append(
            TreeFeature(
                tree_id=st.tree_id,
                x=round(st.x, 3),
                y=round(st.y, 3),
                z_base=round(st.z_base, 3),
                top_z=round(st.top_z, 3),
                height_m=round(st.height_m, 2),
                crown_base_m=round(st.crown_base_m, 2),
                crown_area_m2=round(st.crown_area_m2, 2),
                crown_diameter_m=round(st.crown_diameter_m, 2),
                crown_volume_m3=round(st.crown_volume_m3, 2),
                dbh_cm=bm.dbh_cm,
                agb_kg=bm.agb_kg,
                carbon_kg=bm.carbon_kg,
                co2e_kg=bm.co2e_kg,
                point_count=int(len(st.point_indices)),
                lod=lod,
            )
        )

    # 6. Export standard GIS artifacts (.tif, .geojson, .csv) isolated by digest
    exports = export_gis_artifacts(
        out_dir=out_dir,
        surfaces=surfaces,
        trees=tree_features,
        biomass_grid=biomass_out.biomass_grid,
        x_center=cloud.x_center,
        y_center=cloud.y_center,
        z_base_utm=z_base_utm,
        epsg=cloud.epsg,
        export_prefix=f"{digest}/",
    )

    # 7. Deterministic point cloud downsampling for WebGL payload budget
    n_clean = len(cloud.xyz_local)
    if n_clean > req.max_render_points:
        rng = np.random.default_rng(42)
        sel = np.sort(rng.choice(n_clean, size=req.max_render_points, replace=False))
    else:
        sel = np.arange(n_clean, dtype=np.int32)

    pts_render = np.nan_to_num(cloud.xyz_local[sel], nan=0.0)
    zn_render = np.nan_to_num(surfaces.z_norm[sel], nan=0.0)
    cls_render = cloud.classification[sel]
    int_render = np.nan_to_num(cloud.intensity[sel], nan=0.5)
    tid_render = seg.point_tree_ids[sel]

    dtm_flat = np.round(np.nan_to_num(surfaces.dtm.ravel(), nan=0.0), 3).tolist()
    dsm_flat = np.round(np.nan_to_num(surfaces.dsm.ravel(), nan=0.0), 3).tolist()
    chm_flat = np.round(np.nan_to_num(surfaces.chm.ravel(), nan=0.0), 3).tolist()

    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 1)
    area_ha = round(surfaces.footprint_area_ha, 4)

    bundle = SceneBundleResponse(
        metadata=SceneMetadata(
            dataset_id=req.dataset_id,
            dataset_name=dataset_name,
            origin_utm=OriginUTM(
                x_center=round(cloud.x_center, 3),
                y_center=round(cloud.y_center, 3),
                z_base=round(z_base_utm, 3),
                epsg=cloud.epsg,
            ),
            bounds_local=BoundsLocal(
                x_min=round(float(cloud.xyz_local[:, 0].min()), 2),
                x_max=round(float(cloud.xyz_local[:, 0].max()), 2),
                y_min=round(float(cloud.xyz_local[:, 1].min()), 2),
                y_max=round(float(cloud.xyz_local[:, 1].max()), 2),
                z_min=round(float(min(surfaces.dtm.min(), cloud.xyz_local[:, 2].min())), 2),
                z_max=round(float(max(surfaces.dsm.max(), cloud.xyz_local[:, 2].max())), 2),
            ),
            point_count_raw=cloud.point_count_raw,
            point_count_clean=n_clean,
            point_count_render=int(len(sel)),
            area_ha=area_ha,
            processing_time_ms=elapsed_ms,
            params=req,
        ),
        stand_summary=biomass_out.stand_summary,
        surfaces=SurfacesData(
            nx=surfaces.nx,
            ny=surfaces.ny,
            grid_res=surfaces.grid_res,
            x_min=round(surfaces.x_min, 3),
            y_min=round(surfaces.y_min, 3),
            dtm=dtm_flat,
            dsm=dsm_flat,
            chm=chm_flat,
        ),
        point_cloud=PointCloudData(
            count=int(len(sel)),
            positions=np.round(pts_render.ravel(), 2).tolist(),
            z_norm=np.round(zn_render, 2).tolist(),
            classification=cls_render.tolist(),
            intensity=np.round(int_render, 3).tolist(),
            tree_ids=tid_render.tolist(),
        ),
        trees=tree_features,
        biomass_grid=biomass_out.biomass_grid,
        exports=exports,
    )

    json_text = bundle.model_dump_json()
    cache_path.write_text(json_text, encoding="utf-8")
    return bundle


def run_forest_pipeline_json(req: ProcessRequest) -> str:
    """Fast-path returning pre-serialized SceneBundle JSON string without double Pydantic round-trip."""
    las_path, _ = resolve_dataset_path(req.dataset_id)
    digest = _compute_cache_digest(req.dataset_id, las_path, req)
    out_dir = PROCESSED_DATA_DIR / req.dataset_id / digest
    cache_path = out_dir / "bundle.json"
    expected = ["dtm.tif", "dsm.tif", "chm.tif", "trees_lod0.geojson", "biomass_grid.geojson", "forest_inventory.csv"]
    if not req.force_recompute and cache_path.exists() and all((out_dir / f).exists() for f in expected):
        return cache_path.read_text(encoding="utf-8")
    bundle = run_forest_pipeline(req)
    return cache_path.read_text(encoding="utf-8") if cache_path.exists() else bundle.model_dump_json()
