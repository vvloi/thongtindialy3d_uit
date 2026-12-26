"""Pure PostgreSQL/PostGIS implementation of ForestDatabaseRepository (psycopg3 + pool)."""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path

from app.config import (
    BUILTIN_DATASETS,
    BUILTIN_SEED_DIR,
    POSTGIS_AUTO_INIT,
    POSTGIS_AUTO_SEED,
    POSTGIS_POOL_MAX,
    POSTGIS_POOL_MIN,
    POSTGIS_SCHEMA_PATH,
)
from app.repositories.interfaces import (
    DatabaseNotConfiguredError,
    DatasetMeta,
    ExportArtifactBlob,
    ForestDatabaseRepository,
)
from app.schemas import (
    DatasetInfo,
    NearbyTreeRecord,
    ProcessingRunRecord,
    SceneBundleResponse,
    TreeFeature,
)

logger = logging.getLogger(__name__)


def _parse_srid(epsg: str) -> int:
    try:
        return int(str(epsg).split(":")[-1])
    except (TypeError, ValueError):
        return 32610


def build_crown_polygon_wkt(tree: TreeFeature, x_center: float, y_center: float) -> str:
    """Build valid closed 2D WKT POLYGON for a tree's LoD 0 canopy footprint in UTM coordinates."""
    pts = [(round(px + x_center, 3), round(py + y_center, 3)) for px, py in tree.lod.lod0_polygon]
    if len(pts) < 3:
        cx, cy = round(tree.x + x_center, 3), round(tree.y + y_center, 3)
        r = max(0.5, round(tree.crown_diameter_m * 0.5, 3))
        pts = [(cx - r, cy - r), (cx + r, cy - r), (cx + r, cy + r), (cx - r, cy + r)]
    if pts[0] != pts[-1]:
        pts.append(pts[0])
    coords = ", ".join(f"{x} {y}" for x, y in pts)
    return f"POLYGON(({coords}))"


def build_crown_polyhedral_wkt(
    tree: TreeFeature,
    x_center: float,
    y_center: float,
    z_base_utm: float,
) -> str | None:
    """Build closed 3D WKT POLYHEDRALSURFACE Z from a tree's LoD 3 ConvexHull mesh."""
    verts = tree.lod.lod3_mesh.vertices
    faces = tree.lod.lod3_mesh.faces
    if len(verts) < 12 or len(faces) < 12 or len(faces) % 3 != 0:
        return None

    tx = tree.x + x_center
    ty = tree.y + y_center
    tz = tree.z_base + z_base_utm

    patches: list[str] = []
    for i in range(0, len(faces), 3):
        tri_pts: list[str] = []
        for idx in (faces[i], faces[i + 1], faces[i + 2]):
            if idx * 3 + 2 >= len(verts):
                return None
            vx = round(verts[idx * 3] + tx, 3)
            vy = round(verts[idx * 3 + 1] + ty, 3)
            vz = round(verts[idx * 3 + 2] + tz, 3)
            tri_pts.append(f"{vx} {vy} {vz}")
        tri_pts.append(tri_pts[0])
        patches.append(f"(({', '.join(tri_pts)}))")

    return f"POLYHEDRALSURFACE Z ({', '.join(patches)})"


class PostGISRepository(ForestDatabaseRepository):
    """Stores 100% of datasets, caches, GIS exports, and spatial geometries in PostgreSQL/PostGIS."""

    def __init__(
        self,
        database_url: str,
        schema_path: Path = POSTGIS_SCHEMA_PATH,
        seed_dir: Path = BUILTIN_SEED_DIR,
        auto_init: bool = POSTGIS_AUTO_INIT,
        auto_seed: bool = POSTGIS_AUTO_SEED,
        pool_min: int = POSTGIS_POOL_MIN,
        pool_max: int = POSTGIS_POOL_MAX,
    ) -> None:
        self._database_url = database_url
        self._schema_path = schema_path
        self._seed_dir = seed_dir
        self._auto_init = auto_init
        self._auto_seed = auto_seed
        self._pool_min = pool_min
        self._pool_max = pool_max
        self._pool = None

    def _ensure_pool(self):
        if not self._database_url:
            raise DatabaseNotConfiguredError(
                "DATABASE_URL is required (file store has been removed). Set it in backend/.env or Azure secrets."
            )
        if self._pool is None:
            from psycopg_pool import ConnectionPool

            self._pool = ConnectionPool(
                conninfo=self._database_url,
                min_size=self._pool_min,
                max_size=self._pool_max,
                open=True,
                timeout=8.0,
            )
        return self._pool

    def initialize(self) -> None:
        pool = self._ensure_pool()
        if self._auto_init and self._schema_path.is_file():
            ddl = self._schema_path.read_text(encoding="utf-8")
            with pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute(ddl)
                conn.commit()
            logger.info("Initialized PostGIS DB-only schema from %s", self._schema_path)

    def seed_builtin_datasets(self) -> None:
        """Seed read-only r-lidar/lidR built-in LAZ bytes once if missing in `datasets`."""
        if not self._auto_seed or not self._seed_dir.is_dir():
            return
        pool = self._ensure_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                for ds_id, meta in BUILTIN_DATASETS.items():
                    cur.execute(
                        "SELECT raw_bytes IS NOT NULL AND content_sha256 <> '' FROM datasets WHERE dataset_id = %s",
                        (ds_id,),
                    )
                    row = cur.fetchone()
                    if row and row[0]:
                        continue
                    seed_path = self._seed_dir / meta["filename"]
                    if not seed_path.is_file():
                        continue
                    raw = seed_path.read_bytes()
                    digest = hashlib.sha256(raw).hexdigest()[:16]
                    size_kb = round(len(raw) / 1024.0, 1)
                    cur.execute(
                        """
                        INSERT INTO datasets (
                            dataset_id, display_name, filename, description,
                            file_size_kb, source_kind, license_note, content_sha256, raw_bytes, updated_at
                        ) VALUES (%s, %s, %s, %s, %s, 'builtin', %s, %s, %s, NOW())
                        ON CONFLICT (dataset_id) DO UPDATE SET
                            display_name = EXCLUDED.display_name,
                            filename = EXCLUDED.filename,
                            description = EXCLUDED.description,
                            file_size_kb = EXCLUDED.file_size_kb,
                            license_note = EXCLUDED.license_note,
                            content_sha256 = EXCLUDED.content_sha256,
                            raw_bytes = EXCLUDED.raw_bytes,
                            updated_at = NOW()
                        """,
                        (
                            ds_id,
                            meta["name"],
                            meta["filename"],
                            meta["description"],
                            size_kb,
                            meta.get("license_note", "r-lidar/lidR sample (GPL-3)"),
                            digest,
                            raw,
                        ),
                    )
                    logger.info("Seeded builtin dataset %s (%s KB) into PostgreSQL", ds_id, size_kb)
            conn.commit()

    def close(self) -> None:
        if self._pool is not None:
            self._pool.close()
            self._pool = None

    def ping(self) -> bool:
        try:
            pool = self._ensure_pool()
            with pool.connection() as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1")
                    row = cur.fetchone()
                    return bool(row and row[0] == 1)
        except Exception as exc:
            logger.warning("PostGIS ping failed: %s", exc)
            return False

    def list_datasets(self) -> list[DatasetInfo]:
        pool = self._ensure_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT dataset_id, display_name, description, filename, file_size_kb
                    FROM datasets
                    ORDER BY CASE source_kind WHEN 'builtin' THEN 0 ELSE 1 END,
                             CASE dataset_id WHEN 'mixed_conifer' THEN 0 WHEN 'megaplot' THEN 1 ELSE 2 END,
                             dataset_id ASC
                    """
                )
                rows = cur.fetchall()
        return [
            DatasetInfo(
                id=str(r[0]),
                name=str(r[1]),
                description=str(r[2]),
                filename=str(r[3]),
                file_size_kb=float(r[4]),
            )
            for r in rows
        ]

    def get_dataset_meta(self, dataset_id: str) -> DatasetMeta:
        pool = self._ensure_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT dataset_id, display_name, filename, description,
                           source_kind, file_size_kb, content_sha256
                    FROM datasets
                    WHERE dataset_id = %s
                    """,
                    (dataset_id,),
                )
                row = cur.fetchone()
        if not row:
            raise FileNotFoundError(f"Unknown dataset_id: {dataset_id}")
        return DatasetMeta(
            dataset_id=str(row[0]),
            display_name=str(row[1]),
            filename=str(row[2]),
            description=str(row[3]),
            source_kind=str(row[4]),
            file_size_kb=float(row[5]),
            content_sha256=str(row[6]).strip(),
        )

    def get_dataset_raw_bytes(self, dataset_id: str) -> bytes:
        pool = self._ensure_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT raw_bytes FROM datasets WHERE dataset_id = %s",
                    (dataset_id,),
                )
                row = cur.fetchone()
        if not row or row[0] is None:
            raise FileNotFoundError(f"Dataset binary not found in database: {dataset_id}")
        return bytes(row[0])

    def save_uploaded_dataset(
        self,
        info: DatasetInfo,
        raw_bytes: bytes,
        content_sha256: str,
    ) -> DatasetInfo:
        pool = self._ensure_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO datasets (
                        dataset_id, display_name, filename, description,
                        file_size_kb, source_kind, license_note, content_sha256, raw_bytes, updated_at
                    ) VALUES (%s, %s, %s, %s, %s, 'upload', 'User uploaded', %s, %s, NOW())
                    ON CONFLICT (dataset_id) DO UPDATE SET
                        display_name = EXCLUDED.display_name,
                        filename = EXCLUDED.filename,
                        description = EXCLUDED.description,
                        file_size_kb = EXCLUDED.file_size_kb,
                        source_kind = 'upload',
                        content_sha256 = EXCLUDED.content_sha256,
                        raw_bytes = EXCLUDED.raw_bytes,
                        updated_at = NOW()
                    """,
                    (
                        info.id,
                        info.name,
                        info.filename,
                        info.description,
                        info.file_size_kb,
                        content_sha256,
                        raw_bytes,
                    ),
                )
            conn.commit()
        return info

    def get_bundle_gz(self, dataset_id: str, digest: str) -> bytes | None:
        pool = self._ensure_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT pr.bundle_gz
                    FROM processing_runs pr
                    WHERE pr.dataset_id = %s
                      AND pr.digest = %s
                      AND pr.bundle_gz IS NOT NULL
                      AND (SELECT COUNT(*) FROM export_artifacts ea WHERE ea.run_id = pr.run_id) >= 6
                    """,
                    (dataset_id, digest),
                )
                row = cur.fetchone()
        if not row or row[0] is None:
            return None
        return bytes(row[0])

    def save_pipeline_run(
        self,
        meta: DatasetMeta,
        bundle: SceneBundleResponse,
        digest: str,
        bundle_gz: bytes,
        export_blobs: dict[str, tuple[str, bytes]],
    ) -> None:
        pool = self._ensure_pool()
        bmeta = bundle.metadata
        params = bmeta.params
        summary = bundle.stand_summary
        x_center = bmeta.origin_utm.x_center
        y_center = bmeta.origin_utm.y_center
        z_base_utm = bmeta.origin_utm.z_base
        srid = _parse_srid(bmeta.origin_utm.epsg)

        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO processing_runs (
                        dataset_id, digest, grid_res, min_tree_height, biome, wood_density,
                        max_render_points, epsg, origin_x_utm, origin_y_utm, z_base_utm,
                        area_ha, point_count_raw, point_count_clean, point_count_render,
                        tree_count, agb_ton_per_ha, aba_agb_ton_per_ha, total_carbon_ton,
                        total_co2e_ton, processing_time_ms, bundle_rel_path, bundle_gz
                    ) VALUES (
                        %s, %s, %s, %s, %s, %s,
                        %s, %s, %s, %s, %s,
                        %s, %s, %s, %s,
                        %s, %s, %s, %s,
                        %s, %s, %s, %s
                    )
                    ON CONFLICT (dataset_id, digest) DO UPDATE SET
                        processing_time_ms = EXCLUDED.processing_time_ms,
                        tree_count = EXCLUDED.tree_count,
                        agb_ton_per_ha = EXCLUDED.agb_ton_per_ha,
                        aba_agb_ton_per_ha = EXCLUDED.aba_agb_ton_per_ha,
                        total_carbon_ton = EXCLUDED.total_carbon_ton,
                        total_co2e_ton = EXCLUDED.total_co2e_ton,
                        bundle_rel_path = EXCLUDED.bundle_rel_path,
                        bundle_gz = EXCLUDED.bundle_gz,
                        created_at = NOW()
                    RETURNING run_id
                    """,
                    (
                        meta.dataset_id,
                        digest,
                        params.grid_res,
                        params.min_tree_height,
                        params.biome,
                        params.wood_density,
                        params.max_render_points,
                        bmeta.origin_utm.epsg,
                        x_center,
                        y_center,
                        z_base_utm,
                        bmeta.area_ha,
                        bmeta.point_count_raw,
                        bmeta.point_count_clean,
                        bmeta.point_count_render,
                        summary.tree_count,
                        summary.agb_ton_per_ha,
                        summary.aba_agb_ton_per_ha,
                        summary.total_carbon_ton,
                        summary.total_co2e_ton,
                        bmeta.processing_time_ms,
                        f"pg://processing_runs/{meta.dataset_id}/{digest}",
                        bundle_gz,
                    ),
                )
                run_id = int(cur.fetchone()[0])

                cur.execute("DELETE FROM forest_tree WHERE run_id = %s", (run_id,))
                cur.execute("DELETE FROM biomass_grid_cell WHERE run_id = %s", (run_id,))
                cur.execute("DELETE FROM export_artifacts WHERE run_id = %s", (run_id,))

                tree_rows = []
                for t in bundle.trees:
                    poly_wkt = build_crown_polygon_wkt(t, x_center, y_center)
                    hull_wkt = build_crown_polyhedral_wkt(t, x_center, y_center, z_base_utm)
                    tree_rows.append(
                        (
                            run_id,
                            meta.dataset_id,
                            digest,
                            t.tree_id,
                            round(t.x + x_center, 3),
                            round(t.y + y_center, 3),
                            round(t.z_base + z_base_utm, 3),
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
                            poly_wkt,
                            srid,
                            hull_wkt,
                            srid,
                        )
                    )
                if tree_rows:
                    cur.executemany(
                        """
                        INSERT INTO forest_tree (
                            run_id, dataset_id, digest, tree_id, utm_x, utm_y, ground_z_m,
                            height_m, crown_base_m, crown_area_m2, crown_diameter_m, crown_volume_m3,
                            dbh_cm, agb_kg, carbon_kg, co2e_kg, point_count, crown_lod0, crown_lod3
                        ) VALUES (
                            %s, %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, %s,
                            ST_GeomFromText(%s::text, %s::int),
                            ST_GeomFromText(%s::text, %s::int)
                        )
                        """,
                        tree_rows,
                    )

                half = 0.5 * bundle.biomass_grid.cell_size
                grid_rows = []
                for c in bundle.biomass_grid.cells:
                    cx = c.x_center + x_center
                    cy = c.y_center + y_center
                    wkt = (
                        f"POLYGON(({cx - half:.3f} {cy - half:.3f}, {cx + half:.3f} {cy - half:.3f}, "
                        f"{cx + half:.3f} {cy + half:.3f}, {cx - half:.3f} {cy + half:.3f}, "
                        f"{cx - half:.3f} {cy - half:.3f}))"
                    )
                    grid_rows.append(
                        (
                            run_id,
                            meta.dataset_id,
                            digest,
                            c.ix,
                            c.iy,
                            bundle.biomass_grid.cell_size,
                            c.agb_ton_ha,
                            c.chm_p95,
                            c.canopy_cover_pct,
                            c.tree_count,
                            wkt,
                            srid,
                        )
                    )
                if grid_rows:
                    cur.executemany(
                        """
                        INSERT INTO biomass_grid_cell (
                            run_id, dataset_id, digest, ix, iy, cell_size_m,
                            agb_ton_ha, chm_p95, canopy_cover_pct, tree_count, cell_geom
                        ) VALUES (
                            %s, %s, %s, %s, %s, %s,
                            %s, %s, %s, %s, ST_GeomFromText(%s::text, %s::int)
                        )
                        """,
                        grid_rows,
                    )

                artifact_rows = [
                    (run_id, meta.dataset_id, digest, fname, media_type, len(content), content)
                    for fname, (media_type, content) in export_blobs.items()
                ]
                if artifact_rows:
                    cur.executemany(
                        """
                        INSERT INTO export_artifacts (
                            run_id, dataset_id, digest, filename, media_type, size_bytes, content
                        ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                        """,
                        artifact_rows,
                    )
            conn.commit()

    def get_export_artifact(
        self,
        dataset_id: str,
        digest: str,
        filename: str,
    ) -> ExportArtifactBlob | None:
        pool = self._ensure_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT filename, media_type, content
                    FROM export_artifacts
                    WHERE dataset_id = %s AND digest = %s AND filename = %s
                    """,
                    (dataset_id, digest, filename),
                )
                row = cur.fetchone()
        if not row:
            return None
        return ExportArtifactBlob(
            filename=str(row[0]),
            media_type=str(row[1]),
            content=bytes(row[2]),
        )

    def list_runs(self, dataset_id: str | None = None, limit: int = 20) -> list[ProcessingRunRecord]:
        pool = self._ensure_pool()
        sql = """
            SELECT dataset_id, digest, grid_res, min_tree_height, biome, wood_density,
                   tree_count, agb_ton_per_ha, aba_agb_ton_per_ha, total_carbon_ton,
                   processing_time_ms, epsg, created_at::text
            FROM processing_runs
        """
        params: list[object] = []
        if dataset_id:
            sql += " WHERE dataset_id = %s"
            params.append(dataset_id)
        sql += " ORDER BY created_at DESC LIMIT %s"
        params.append(max(1, min(limit, 200)))

        with pool.connection() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, tuple(params))
                rows = cur.fetchall()

        return [
            ProcessingRunRecord(
                dataset_id=str(r[0]),
                digest=str(r[1]).strip(),
                grid_res=float(r[2]),
                min_tree_height=float(r[3]),
                biome=str(r[4]),
                wood_density=float(r[5]),
                tree_count=int(r[6]),
                agb_ton_per_ha=float(r[7]),
                aba_agb_ton_per_ha=float(r[8]),
                total_carbon_ton=float(r[9]),
                processing_time_ms=float(r[10]),
                epsg=str(r[11]),
                created_at=str(r[12]),
            )
            for r in rows
        ]

    def find_trees_nearby(
        self,
        dataset_id: str,
        utm_x: float,
        utm_y: float,
        radius_m: float,
        digest: str | None = None,
        limit: int = 50,
    ) -> list[NearbyTreeRecord]:
        pool = self._ensure_pool()
        with pool.connection() as conn:
            with conn.cursor() as cur:
                if digest is None:
                    cur.execute(
                        """
                        SELECT digest, epsg FROM processing_runs
                        WHERE dataset_id = %s
                        ORDER BY created_at DESC LIMIT 1
                        """,
                        (dataset_id,),
                    )
                else:
                    cur.execute(
                        """
                        SELECT digest, epsg FROM processing_runs
                        WHERE dataset_id = %s AND digest = %s
                        LIMIT 1
                        """,
                        (dataset_id, digest),
                    )
                run_row = cur.fetchone()
                if not run_row:
                    return []
                target_digest = str(run_row[0]).strip()
                srid = _parse_srid(str(run_row[1]))

                cur.execute(
                    """
                    SELECT t.dataset_id, t.digest, t.tree_id, t.utm_x, t.utm_y,
                           t.height_m, t.crown_diameter_m, t.dbh_cm, t.agb_kg, t.carbon_kg,
                           ST_Distance(t.crown_lod0, ST_SetSRID(ST_MakePoint(%s, %s), %s)) AS distance_m
                    FROM forest_tree t
                    WHERE t.dataset_id = %s
                      AND t.digest = %s
                      AND ST_DWithin(t.crown_lod0, ST_SetSRID(ST_MakePoint(%s, %s), %s), %s)
                    ORDER BY distance_m ASC
                    LIMIT %s
                    """,
                    (
                        utm_x,
                        utm_y,
                        srid,
                        dataset_id,
                        target_digest,
                        utm_x,
                        utm_y,
                        srid,
                        max(0.0, radius_m),
                        max(1, min(limit, 500)),
                    ),
                )
                rows = cur.fetchall()

        return [
            NearbyTreeRecord(
                dataset_id=str(r[0]),
                digest=str(r[1]).strip(),
                tree_id=int(r[2]),
                utm_x=float(r[3]),
                utm_y=float(r[4]),
                height_m=float(r[5]),
                crown_diameter_m=float(r[6]),
                dbh_cm=float(r[7]),
                agb_kg=float(r[8]),
                carbon_kg=float(r[9]),
                distance_m=round(float(r[10]), 3),
            )
            for r in rows
        ]
