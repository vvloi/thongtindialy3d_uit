"""Forest LiDAR pipeline orchestration service backed 100% by PostgreSQL/PostGIS."""

from __future__ import annotations

import gzip
import hashlib
import json
import time
import numpy as np

from app.pipeline.biomass_estimator import estimate_forest_biomass
from app.pipeline.gis_exporter import export_gis_artifacts_bytes
from app.pipeline.lidar_io import load_and_clean_lidar_bytes
from app.pipeline.lod_builder import generate_tree_lods
from app.pipeline.surface_models import build_dtm_dsm_chm
from app.pipeline.tree_segmentation import segment_individual_trees
from app.repositories.interfaces import DatasetMeta, ForestDatabaseRepository
from app.schemas import (
    BoundsLocal,
    HealthResponse,
    NearbyTreeRecord,
    OriginUTM,
    PointCloudData,
    ProcessingRunRecord,
    ProcessRequest,
    SceneBundleResponse,
    SceneMetadata,
    SurfacesData,
    TreeFeature,
)


class ForestPipelineService:
    """Runs LiDAR compute kernel strictly in memory and caches/persists everything in PostGIS."""

    def __init__(self, db_repo: ForestDatabaseRepository) -> None:
        self._db_repo = db_repo

    @staticmethod
    def compute_cache_digest(meta: DatasetMeta, req: ProcessRequest) -> str:
        payload = (
            f"{meta.dataset_id}|{meta.content_sha256}|"
            f"{req.grid_res}|{req.min_tree_height}|{req.biome}|"
            f"{req.wood_density}|{req.max_render_points}"
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]

    def _compute_and_persist(
        self,
        meta: DatasetMeta,
        digest: str,
        req: ProcessRequest,
    ) -> tuple[SceneBundleResponse, str]:
        raw_bytes = self._db_repo.get_dataset_raw_bytes(meta.dataset_id)
        t0 = time.perf_counter()

        # 1. Decode & clean LiDAR point cloud strictly in memory
        cloud = load_and_clean_lidar_bytes(raw_bytes, source_name=meta.filename)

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

        # 6. Serialize 6 standard GIS artifacts in memory for DB `export_artifacts` table
        exports, export_blobs = export_gis_artifacts_bytes(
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
                dataset_id=meta.dataset_id,
                dataset_name=meta.display_name,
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
        bundle_gz = gzip.compress(json_text.encode("utf-8"), compresslevel=6)
        self._db_repo.save_pipeline_run(
            meta=meta,
            bundle=bundle,
            digest=digest,
            bundle_gz=bundle_gz,
            export_blobs=export_blobs,
        )
        return bundle, json_text

    def run_pipeline(self, req: ProcessRequest) -> SceneBundleResponse:
        meta = self._db_repo.get_dataset_meta(req.dataset_id)
        digest = self.compute_cache_digest(meta, req)

        if not req.force_recompute:
            cached_gz = self._db_repo.get_bundle_gz(meta.dataset_id, digest)
            if cached_gz is not None:
                cached_text = gzip.decompress(cached_gz).decode("utf-8")
                return SceneBundleResponse.model_validate(json.loads(cached_text))

        bundle, _ = self._compute_and_persist(meta, digest, req)
        return bundle

    def run_pipeline_json(self, req: ProcessRequest) -> str:
        """Fast-path returning pre-serialized JSON directly from PostgreSQL `bundle_gz` cache."""
        meta = self._db_repo.get_dataset_meta(req.dataset_id)
        digest = self.compute_cache_digest(meta, req)

        if not req.force_recompute:
            cached_gz = self._db_repo.get_bundle_gz(meta.dataset_id, digest)
            if cached_gz is not None:
                return gzip.decompress(cached_gz).decode("utf-8")

        _, json_text = self._compute_and_persist(meta, digest, req)
        return json_text

    def get_health_status(self) -> HealthResponse:
        connected = self._db_repo.ping()
        return HealthResponse(
            status="ok" if connected else "degraded",
            storage_mode="postgis",
            database_connected=connected,
        )

    def list_runs(self, dataset_id: str | None = None, limit: int = 20) -> list[ProcessingRunRecord]:
        return self._db_repo.list_runs(dataset_id=dataset_id, limit=limit)

    def find_trees_nearby(
        self,
        dataset_id: str,
        utm_x: float,
        utm_y: float,
        radius_m: float = 20.0,
        digest: str | None = None,
        limit: int = 50,
    ) -> list[NearbyTreeRecord]:
        return self._db_repo.find_trees_nearby(
            dataset_id=dataset_id,
            utm_x=utm_x,
            utm_y=utm_y,
            radius_m=radius_m,
            digest=digest,
            limit=limit,
        )
