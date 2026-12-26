"""Comprehensive backend verification & edge-case tests (14 tests, 100% isolated in-memory DB stub)."""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import math
import laspy
import numpy as np
import pytest
import rasterio
from fastapi.testclient import TestClient
from rasterio.io import MemoryFile
from shapely.geometry import Polygon

from app.config import BUILTIN_DATASETS, BUILTIN_SEED_DIR
from app.dependencies import (
    get_db_repository,
    get_forest_service,
    reset_dependencies,
)
from app.main import app
from app.pipeline.lidar_io import (
    InvalidLidarDataError,
    ensure_ground_classification,
    load_and_clean_lidar_bytes,
)
from app.pipeline.surface_models import build_dtm_dsm_chm
from app.repositories.interfaces import (
    DatabaseNotConfiguredError,
    DatasetMeta,
    ExportArtifactBlob,
    ForestDatabaseRepository,
)
from app.repositories.postgis_repo import (
    build_crown_polygon_wkt,
    build_crown_polyhedral_wkt,
)
from app.schemas import (
    DatasetInfo,
    NearbyTreeRecord,
    ProcessingRunRecord,
    ProcessRequest,
    SceneBundleResponse,
)


def _synthetic_las_bytes(
    x: np.ndarray,
    y: np.ndarray,
    z: np.ndarray,
    classification: np.ndarray | None = None,
    intensity: np.ndarray | None = None,
) -> bytes:
    header = laspy.LasHeader(point_format=3, version="1.2")
    header.offsets = np.array([float(np.min(x)), float(np.min(y)), float(np.min(z))])
    header.scales = np.array([0.01, 0.01, 0.01])
    las = laspy.LasData(header)
    las.x = x
    las.y = y
    las.z = z
    if classification is not None:
        las.classification = classification.astype(np.uint8)
    if intensity is not None:
        las.intensity = intensity.astype(np.uint16)
    buf = io.BytesIO()
    las.write(buf)
    return buf.getvalue()


class InMemoryForestDBRepository(ForestDatabaseRepository):
    """Pure RAM implementation of ForestDatabaseRepository — zero disk store & zero Supabase writes."""

    def __init__(self, connected: bool = True) -> None:
        self._connected = connected
        self._datasets: dict[str, tuple[DatasetMeta, bytes]] = {}
        self._runs: dict[tuple[str, str], tuple[ProcessingRunRecord, bytes]] = {}
        self._exports: dict[tuple[str, str, str], ExportArtifactBlob] = {}
        self._trees: dict[tuple[str, str], list[NearbyTreeRecord]] = {}

    def initialize(self) -> None:
        return None

    def seed_builtin_datasets(self) -> None:
        for ds_id, meta in BUILTIN_DATASETS.items():
            p = BUILTIN_SEED_DIR / meta["filename"]
            if p.is_file():
                raw = p.read_bytes()
                self._datasets[ds_id] = (
                    DatasetMeta(
                        dataset_id=ds_id,
                        display_name=meta["name"],
                        filename=meta["filename"],
                        description=meta["description"],
                        source_kind="builtin",
                        file_size_kb=round(len(raw) / 1024.0, 1),
                        content_sha256=hashlib.sha256(raw).hexdigest()[:16],
                    ),
                    raw,
                )

    def close(self) -> None:
        return None

    def ping(self) -> bool:
        return self._connected

    def list_datasets(self) -> list[DatasetInfo]:
        return [
            DatasetInfo(
                id=m.dataset_id,
                name=m.display_name,
                description=m.description,
                filename=m.filename,
                file_size_kb=m.file_size_kb,
            )
            for m, _ in self._datasets.values()
        ]

    def get_dataset_meta(self, dataset_id: str) -> DatasetMeta:
        if dataset_id not in self._datasets:
            raise FileNotFoundError(f"Unknown dataset_id: {dataset_id}")
        return self._datasets[dataset_id][0]

    def get_dataset_raw_bytes(self, dataset_id: str) -> bytes:
        if dataset_id not in self._datasets:
            raise FileNotFoundError(f"Unknown dataset_id: {dataset_id}")
        return self._datasets[dataset_id][1]

    def save_uploaded_dataset(
        self,
        info: DatasetInfo,
        raw_bytes: bytes,
        content_sha256: str,
    ) -> DatasetInfo:
        meta = DatasetMeta(
            dataset_id=info.id,
            display_name=info.name,
            filename=info.filename,
            description=info.description,
            source_kind="upload",
            file_size_kb=info.file_size_kb,
            content_sha256=content_sha256,
        )
        self._datasets[info.id] = (meta, raw_bytes)
        return info

    def get_bundle_gz(self, dataset_id: str, digest: str) -> bytes | None:
        item = self._runs.get((dataset_id, digest))
        return item[1] if item is not None else None

    def save_pipeline_run(
        self,
        meta: DatasetMeta,
        bundle: SceneBundleResponse,
        digest: str,
        bundle_gz: bytes,
        export_blobs: dict[str, tuple[str, bytes]],
    ) -> None:
        rec = ProcessingRunRecord(
            dataset_id=meta.dataset_id,
            digest=digest,
            grid_res=bundle.metadata.params.grid_res,
            min_tree_height=bundle.metadata.params.min_tree_height,
            biome=bundle.metadata.params.biome,
            wood_density=bundle.metadata.params.wood_density,
            tree_count=bundle.stand_summary.tree_count,
            agb_ton_per_ha=bundle.stand_summary.agb_ton_per_ha,
            aba_agb_ton_per_ha=bundle.stand_summary.aba_agb_ton_per_ha,
            total_carbon_ton=bundle.stand_summary.total_carbon_ton,
            processing_time_ms=bundle.metadata.processing_time_ms,
            epsg=bundle.metadata.origin_utm.epsg,
            created_at="2026-12-27T00:00:00+00:00",
        )
        self._runs[(meta.dataset_id, digest)] = (rec, bundle_gz)
        for fname, (media_type, content) in export_blobs.items():
            self._exports[(meta.dataset_id, digest, fname)] = ExportArtifactBlob(
                filename=fname,
                media_type=media_type,
                content=content,
            )
        xc = bundle.metadata.origin_utm.x_center
        yc = bundle.metadata.origin_utm.y_center
        self._trees[(meta.dataset_id, digest)] = [
            NearbyTreeRecord(
                dataset_id=meta.dataset_id,
                digest=digest,
                tree_id=t.tree_id,
                utm_x=round(t.x + xc, 3),
                utm_y=round(t.y + yc, 3),
                height_m=t.height_m,
                crown_diameter_m=t.crown_diameter_m,
                dbh_cm=t.dbh_cm,
                agb_kg=t.agb_kg,
                carbon_kg=t.carbon_kg,
                distance_m=0.0,
            )
            for t in bundle.trees
        ]

    def get_export_artifact(
        self,
        dataset_id: str,
        digest: str,
        filename: str,
    ) -> ExportArtifactBlob | None:
        return self._exports.get((dataset_id, digest, filename))

    def list_runs(self, dataset_id: str | None = None, limit: int = 20) -> list[ProcessingRunRecord]:
        items = [r for r, _ in self._runs.values()]
        if dataset_id:
            items = [r for r in items if r.dataset_id == dataset_id]
        return items[:limit]

    def find_trees_nearby(
        self,
        dataset_id: str,
        utm_x: float,
        utm_y: float,
        radius_m: float,
        digest: str | None = None,
        limit: int = 50,
    ) -> list[NearbyTreeRecord]:
        keys = [k for k in self._trees if k[0] == dataset_id and (digest is None or k[1] == digest)]
        if not keys:
            return []
        rows: list[NearbyTreeRecord] = []
        for t in self._trees[keys[-1]]:
            d = math.hypot(t.utm_x - utm_x, t.utm_y - utm_y)
            if d <= radius_m:
                rows.append(t.model_copy(update={"distance_m": round(d, 3)}))
        rows.sort(key=lambda r: r.distance_m)
        return rows[:limit]


class _UnconfiguredDB(InMemoryForestDBRepository):
    def __init__(self) -> None:
        super().__init__(connected=False)

    def list_datasets(self) -> list[DatasetInfo]:
        raise DatabaseNotConfiguredError("DATABASE_URL is required")

    def list_runs(self, dataset_id: str | None = None, limit: int = 20) -> list[ProcessingRunRecord]:
        raise DatabaseNotConfiguredError("DATABASE_URL is required")


_SHARED_MEM_DB = InMemoryForestDBRepository()
_SHARED_MEM_DB.seed_builtin_datasets()


@pytest.fixture(autouse=True)
def _isolate_tests_from_live_postgis() -> None:
    """Route every test through in-memory DB stub so live Supabase is never polluted."""
    reset_dependencies()
    app.dependency_overrides[get_db_repository] = lambda: _SHARED_MEM_DB
    yield
    app.dependency_overrides.clear()
    reset_dependencies()


def _test_svc():
    from app.services.forest_service import ForestPipelineService

    return ForestPipelineService(db_repo=_SHARED_MEM_DB)


def test_01_builtin_laz_seed_files_present_and_readable() -> None:
    for fname, min_pts in (("MixedConifer.laz", 30_000), ("Megaplot.laz", 70_000)):
        path = BUILTIN_SEED_DIR / fname
        assert path.exists(), f"Missing seed file {path}"
        las = laspy.read(str(path))
        assert len(las.x) > min_pts


def test_02_mixed_conifer_physical_lod_and_polygon_invariants() -> None:
    req = ProcessRequest(
        dataset_id="mixed_conifer",
        grid_res=0.5,
        min_tree_height=2.0,
        biome="conifer",
        wood_density=0.45,
        max_render_points=80_000,
        force_recompute=True,
    )
    bundle = _test_svc().run_pipeline(req)

    dtm = np.asarray(bundle.surfaces.dtm, dtype=np.float64)
    dsm = np.asarray(bundle.surfaces.dsm, dtype=np.float64)
    chm = np.asarray(bundle.surfaces.chm, dtype=np.float64)
    assert np.all(np.isfinite(dtm))
    assert np.all(np.isfinite(dsm))
    assert np.all(np.isfinite(chm))
    assert np.all(chm >= 0.0)
    assert np.all(dsm >= dtm - 1e-5)
    assert len(bundle.trees) > 50

    for t in bundle.trees:
        assert 2.0 <= t.height_m <= 50.0
        assert t.crown_diameter_m > 0.5
        assert t.agb_kg > 0.0
        poly = Polygon(t.lod.lod0_polygon)
        assert poly.is_valid, f"Tree {t.tree_id} has self-intersecting LOD0 polygon"
        assert poly.area > 0.01

        p = len(t.lod.lod0_polygon)
        t0 = max(1, p - 2)
        t1 = 4 * p - 4
        t2 = 76 if t.lod.lod2_params.crown_shape == "cone" else 88
        t3 = len(t.lod.lod3_mesh.faces) // 3
        assert t0 < t1 < t2 < t3


def test_03_megaplot_and_tropical_mode() -> None:
    req = ProcessRequest(
        dataset_id="megaplot",
        grid_res=0.5,
        min_tree_height=2.0,
        biome="tropical",
        wood_density=0.60,
        max_render_points=80_000,
        force_recompute=True,
    )
    bundle = _test_svc().run_pipeline(req)
    assert len(bundle.trees) > 300
    assert bundle.stand_summary.agb_ton_per_ha > 0.0
    assert all(t.lod.lod2_params.crown_shape == "ellipsoid" for t in bundle.trees)
    assert not any(math.isnan(v) for v in bundle.surfaces.chm)


def test_04_db_cache_and_export_isolation_by_digest_aud01() -> None:
    svc = _test_svc()
    req_con = ProcessRequest(dataset_id="mixed_conifer", biome="conifer", wood_density=0.45)
    req_tro = ProcessRequest(dataset_id="mixed_conifer", biome="tropical", wood_density=0.60)

    b_con = svc.run_pipeline(req_con)
    b_tro = svc.run_pipeline(req_tro)
    b_con_cached = svc.run_pipeline(req_con)  # DB bundle_gz cache hit

    assert b_con.exports.inventory_csv != b_tro.exports.inventory_csv
    assert b_con_cached.exports.inventory_csv == b_con.exports.inventory_csv

    app.dependency_overrides[get_forest_service] = lambda: svc
    client = TestClient(app)
    r_con = client.get(f"/api/exports/mixed_conifer/{b_con_cached.exports.inventory_csv}")
    r_tro = client.get(f"/api/exports/mixed_conifer/{b_tro.exports.inventory_csv}")
    assert r_con.status_code == 200
    assert r_tro.status_code == 200

    rows_con = list(csv.DictReader(io.StringIO(r_con.text)))
    rows_tro = list(csv.DictReader(io.StringIO(r_tro.text)))
    assert float(rows_con[0]["agb_kg"]) == pytest.approx(b_con_cached.trees[0].agb_kg, abs=0.01)
    assert float(rows_tro[0]["agb_kg"]) == pytest.approx(b_tro.trees[0].agb_kg, abs=0.01)
    assert float(rows_con[0]["agb_kg"]) != float(rows_tro[0]["agb_kg"])


def test_05_upload_rejects_empty_bad_ext_and_corrupt_laz_aud02() -> None:
    client = TestClient(app)
    before_ids = {d["id"] for d in client.get("/api/datasets").json()}

    r_ext = client.post("/api/upload", files={"file": ("notes.txt", b"hello", "text/plain")})
    assert r_ext.status_code == 400

    r_empty = client.post("/api/upload", files={"file": ("empty_bad.laz", b"", "application/octet-stream")})
    assert r_empty.status_code == 400

    r_corrupt = client.post(
        "/api/upload",
        files={"file": ("corrupt_bad.laz", b"NOT_A_VALID_LAS_FILE_CONTENT_12345", "application/octet-stream")},
    )
    assert r_corrupt.status_code == 400

    after_ids = {d["id"] for d in client.get("/api/datasets").json()}
    assert after_ids == before_ids


def test_06_auto_ground_classification_when_class2_missing() -> None:
    rng = np.random.default_rng(7)
    gx = rng.uniform(500000.0, 500030.0, 600)
    gy = rng.uniform(3800000.0, 3800030.0, 600)
    gz = 100.0 + 0.05 * (gx - 500000.0)
    tx = 500015.0 + rng.normal(0.0, 1.4, 250)
    ty = 3800015.0 + rng.normal(0.0, 1.4, 250)
    tz = 101.0 + rng.uniform(2.0, 12.0, 250)

    x = np.concatenate([gx, tx])
    y = np.concatenate([gy, ty])
    z = np.concatenate([gz, tz])
    cls = np.zeros(len(x), dtype=np.uint8)

    updated_cls = ensure_ground_classification(np.column_stack((x, y, z)), cls)
    assert int(np.sum(updated_cls == 2)) > 100

    raw = _synthetic_las_bytes(x, y, z, classification=cls)
    _SHARED_MEM_DB.save_uploaded_dataset(
        DatasetInfo(
            id="custom_pytest_unclassified",
            name="Unclassified",
            description="test",
            filename="pytest_unclassified.las",
            file_size_kb=round(len(raw) / 1024.0, 1),
        ),
        raw,
        hashlib.sha256(raw).hexdigest()[:16],
    )
    bundle = _test_svc().run_pipeline(
        ProcessRequest(dataset_id="custom_pytest_unclassified", force_recompute=True)
    )
    assert bundle.stand_summary.tree_count >= 1
    assert bundle.stand_summary.max_height_m >= 8.0


def test_07_degenerate_collinear_and_too_few_points_aud03() -> None:
    x = np.linspace(-10.0, 10.0, 30)
    y = 2.0 * x
    z = np.linspace(0.0, 1.0, 30)
    xyz = np.column_stack((x, y, z))
    cls = np.full(30, 2, dtype=np.int32)
    surfaces = build_dtm_dsm_chm(xyz, cls, grid_res=1.0)
    assert np.all(np.isfinite(surfaces.dtm))
    assert np.all(np.isfinite(surfaces.chm))

    tiny_bytes = _synthetic_las_bytes(
        np.array([1.0, 2.0, 3.0, 4.0]),
        np.array([1.0, 2.0, 3.0, 4.0]),
        np.array([10.0, 10.0, 10.0, 10.0]),
    )
    with pytest.raises(InvalidLidarDataError):
        load_and_clean_lidar_bytes(tiny_bytes, source_name="tiny.las")


def test_08_zero_trees_high_threshold_edge_case_aud09() -> None:
    rng = np.random.default_rng(11)
    x = rng.uniform(500000.0, 500025.0, 400)
    y = rng.uniform(3800000.0, 3800025.0, 400)
    z = np.where(np.arange(400) < 250, 10.0, 13.5)
    cls = np.where(np.arange(400) < 250, 2, 5).astype(np.uint8)

    raw = _synthetic_las_bytes(x, y, z, classification=cls)
    _SHARED_MEM_DB.save_uploaded_dataset(
        DatasetInfo(
            id="custom_pytest_low_scrub",
            name="Low Scrub",
            description="test",
            filename="pytest_low_scrub.las",
            file_size_kb=round(len(raw) / 1024.0, 1),
        ),
        raw,
        hashlib.sha256(raw).hexdigest()[:16],
    )
    bundle = _test_svc().run_pipeline(
        ProcessRequest(
            dataset_id="custom_pytest_low_scrub",
            min_tree_height=12.0,
            force_recompute=True,
        )
    )
    assert bundle.stand_summary.tree_count == 0
    assert bundle.stand_summary.total_agb_kg == 0.0
    assert bundle.trees == []
    dig, fname = bundle.exports.trees_geojson.split("/", 1)
    blob = _SHARED_MEM_DB.get_export_artifact("custom_pytest_low_scrub", dig, fname)
    assert blob is not None
    parsed = json.loads(blob.content.decode("utf-8"))
    assert parsed["features"] == []


def test_09_export_allowlist_blocks_traversal_aud06() -> None:
    client = TestClient(app)
    r1 = client.get("/api/exports/mixed_conifer/bad_digest/..%2F..%2Frequirements.txt")
    assert r1.status_code == 404
    r2 = client.get("/api/exports/mixed_conifer/bad_digest/../../requirements.txt")
    assert r2.status_code == 404
    r3 = client.get("/api/exports/mixed_conifer/60bf619cd0e5f03e/bundle.json")
    assert r3.status_code == 404


def test_10_diagonal_flight_strip_footprint_area_aud04() -> None:
    rng = np.random.default_rng(19)
    u = rng.uniform(-50.0, 50.0, 2000)
    v = rng.uniform(-4.0, 4.0, 2000)
    cos45 = math.sqrt(0.5)
    x = u * cos45 - v * cos45
    y = u * cos45 + v * cos45
    z = np.where(np.arange(2000) < 1200, 0.0, 12.0)
    cls = np.where(np.arange(2000) < 1200, 2, 5).astype(np.int32)

    surfaces = build_dtm_dsm_chm(np.column_stack((x, y, z)), cls, grid_res=0.5)
    bbox_ha = (surfaces.nx * surfaces.ny * (surfaces.grid_res ** 2)) / 10_000.0
    assert bbox_ha > 0.45
    assert surfaces.footprint_area_ha < 0.25


def test_11_constant_intensity_handling() -> None:
    rng = np.random.default_rng(23)
    x = rng.uniform(0.0, 20.0, 200)
    y = rng.uniform(0.0, 20.0, 200)
    z = np.where(np.arange(200) < 120, 5.0, 11.0)
    cls = np.where(np.arange(200) < 120, 2, 5).astype(np.uint8)
    const_int = np.full(200, 42, dtype=np.uint16)

    raw = _synthetic_las_bytes(x, y, z, classification=cls, intensity=const_int)
    cloud = load_and_clean_lidar_bytes(raw, source_name="const_int.las")
    assert np.all(np.isfinite(cloud.intensity))
    assert np.allclose(cloud.intensity, 0.5)


def test_12_fastapi_end_to_end_and_all_6_db_exports() -> None:
    client = TestClient(app)
    health = client.get("/api/health").json()
    assert health == {
        "status": "ok",
        "storage_mode": "postgis",
        "database_connected": True,
    }

    ds_ids = {d["id"] for d in client.get("/api/datasets").json()}
    assert {"mixed_conifer", "megaplot"}.issubset(ds_ids)

    r_proc = client.post(
        "/api/process",
        json={
            "dataset_id": "mixed_conifer",
            "grid_res": 0.5,
            "min_tree_height": 2.0,
            "biome": "conifer",
            "wood_density": 0.45,
            "max_render_points": 50000,
            "force_recompute": False,
        },
    )
    assert r_proc.status_code == 200
    payload = r_proc.json()
    assert json.dumps(payload, allow_nan=False)

    for key in ("dtm_tif", "dsm_tif", "chm_tif", "trees_geojson", "biomass_grid_geojson", "inventory_csv"):
        rel = payload["exports"][key]
        r_exp = client.get(f"/api/exports/mixed_conifer/{rel}")
        assert r_exp.status_code == 200
        assert len(r_exp.content) > 100

    # Verify in-memory GeoTIFF served from DB BYTEA is valid via rasterio MemoryFile
    chm_bytes = client.get(f"/api/exports/mixed_conifer/{payload['exports']['chm_tif']}").content
    with MemoryFile(chm_bytes) as mem:
        with mem.open() as src:
            arr = src.read(1)
            assert arr.shape == (payload["surfaces"]["ny"], payload["surfaces"]["nx"])
            assert np.all(np.isfinite(arr))

    # Verify valid .laz upload stores straight into DB
    src_bytes = (BUILTIN_SEED_DIR / "MixedConifer.laz").read_bytes()
    r_up = client.post(
        "/api/upload",
        files={"file": ("pytest_valid_upload.laz", io.BytesIO(src_bytes), "application/octet-stream")},
    )
    assert r_up.status_code == 200
    assert r_up.json()["id"] == "custom_pytest_valid_upload"


def test_13_unconfigured_db_reports_degraded_and_503() -> None:
    unconf = _UnconfiguredDB()
    app.dependency_overrides[get_db_repository] = lambda: unconf

    client = TestClient(app)
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json() == {
        "status": "degraded",
        "storage_mode": "postgis",
        "database_connected": False,
    }
    assert client.get("/api/datasets").status_code == 503
    assert client.get("/api/runs").status_code == 503


def test_14_postgis_wkt_builders_and_gzip_cache_roundtrip() -> None:
    svc = _test_svc()
    bundle = svc.run_pipeline(ProcessRequest(dataset_id="mixed_conifer", force_recompute=False))
    meta = _SHARED_MEM_DB.get_dataset_meta("mixed_conifer")
    digest = svc.compute_cache_digest(meta, ProcessRequest(dataset_id="mixed_conifer"))
    cached_gz = _SHARED_MEM_DB.get_bundle_gz("mixed_conifer", digest)
    assert cached_gz is not None
    assert len(cached_gz) < len(gzip.decompress(cached_gz))

    t1 = bundle.trees[0]
    poly_wkt = build_crown_polygon_wkt(
        t1, bundle.metadata.origin_utm.x_center, bundle.metadata.origin_utm.y_center
    )
    hull_wkt = build_crown_polyhedral_wkt(
        t1,
        bundle.metadata.origin_utm.x_center,
        bundle.metadata.origin_utm.y_center,
        bundle.metadata.origin_utm.z_base,
    )
    assert poly_wkt.startswith("POLYGON((") and poly_wkt.endswith("))")
    assert hull_wkt is not None and hull_wkt.startswith("POLYHEDRALSURFACE Z (")

    client = TestClient(app)
    runs = client.get("/api/runs").json()
    assert any(r["dataset_id"] == "mixed_conifer" for r in runs)
    nearby = client.get(
        "/api/trees/nearby?dataset_id=mixed_conifer&utm_x=481305&utm_y=3812966&radius_m=20"
    ).json()
    assert len(nearby) >= 1
