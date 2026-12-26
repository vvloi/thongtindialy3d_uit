"""Comprehensive backend verification & edge-case tests (Gate 2: 12 tests)."""

from __future__ import annotations

import csv
import io
import json
import math
import shutil
from pathlib import Path
import laspy
import numpy as np
import pytest
import rasterio
from fastapi.testclient import TestClient
from shapely.geometry import Polygon

import app.dependencies as deps
from app.config import PROCESSED_DATA_DIR, RAW_DATA_DIR
from app.dependencies import (
    get_artifact_repository,
    get_dataset_repository,
    get_forest_service,
    reset_dependencies,
)
from app.main import app
from app.pipeline.lidar_io import InvalidLidarDataError, ensure_ground_classification, load_and_clean_lidar
from app.pipeline.surface_models import build_dtm_dsm_chm
from app.repositories.interfaces import SpatialDatabaseRepository
from app.repositories.null_spatial_db_repo import NullSpatialDatabaseRepository
from app.repositories.postgis_repo import build_crown_polygon_wkt, build_crown_polyhedral_wkt
from app.schemas import (
    DatasetInfo,
    NearbyTreeRecord,
    ProcessingRunRecord,
    ProcessRequest,
    SceneBundleResponse,
)
from app.services.forest_service import ForestPipelineService


@pytest.fixture(autouse=True)
def _isolate_tests_from_live_postgis(monkeypatch: pytest.MonkeyPatch) -> None:
    """Prevent local .env DATABASE_URL from leaking test writes into live Supabase."""
    monkeypatch.setattr(deps, "DATABASE_URL", "")
    reset_dependencies()
    app.dependency_overrides.clear()
    yield
    app.dependency_overrides.clear()
    reset_dependencies()


def _run_pipeline(req: ProcessRequest) -> SceneBundleResponse:
    return get_forest_service().run_pipeline(req)


def _write_synthetic_las(
    out_path: Path,
    x: np.ndarray,
    y: np.ndarray,
    z: np.ndarray,
    classification: np.ndarray | None = None,
    intensity: np.ndarray | None = None,
) -> None:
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
    las.write(str(out_path))


def test_01_sample_laz_files_present_and_readable() -> None:
    for fname, min_pts in (("MixedConifer.laz", 30_000), ("Megaplot.laz", 70_000)):
        path = RAW_DATA_DIR / fname
        assert path.exists(), f"Missing sample file {path}"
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
    bundle = _run_pipeline(req)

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
    bundle = _run_pipeline(req)
    assert len(bundle.trees) > 300
    assert bundle.stand_summary.agb_ton_per_ha > 0.0
    assert all(t.lod.lod2_params.crown_shape == "ellipsoid" for t in bundle.trees)
    assert not any(math.isnan(v) for v in bundle.surfaces.chm)


def test_04_cache_and_export_isolation_by_digest_aud01() -> None:
    req_con = ProcessRequest(dataset_id="mixed_conifer", biome="conifer", wood_density=0.45)
    req_tro = ProcessRequest(dataset_id="mixed_conifer", biome="tropical", wood_density=0.60)

    b_con = _run_pipeline(req_con)
    b_tro = _run_pipeline(req_tro)
    b_con_cached = _run_pipeline(req_con)  # cache hit after tropical run

    assert b_con.exports.inventory_csv != b_tro.exports.inventory_csv
    assert b_con_cached.exports.inventory_csv == b_con.exports.inventory_csv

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
    assert not (RAW_DATA_DIR / "corrupt_bad.laz").exists()


def test_06_auto_ground_classification_when_class2_missing() -> None:
    rng = np.random.default_rng(7)
    gx = rng.uniform(500000.0, 500030.0, 600)
    gy = rng.uniform(3800000.0, 3800030.0, 600)
    gz = 100.0 + 0.05 * (gx - 500000.0)
    # Add 1 tree canopy cluster centered at (500015, 3800015) reaching +12m
    tx = 500015.0 + rng.normal(0.0, 1.4, 250)
    ty = 3800015.0 + rng.normal(0.0, 1.4, 250)
    tz = 101.0 + rng.uniform(2.0, 12.0, 250)

    x = np.concatenate([gx, tx])
    y = np.concatenate([gy, ty])
    z = np.concatenate([gz, tz])
    cls = np.zeros(len(x), dtype=np.uint8)  # completely unclassified!

    updated_cls = ensure_ground_classification(np.column_stack((x, y, z)), cls)
    assert int(np.sum(updated_cls == 2)) > 100

    tmp_las = RAW_DATA_DIR / "pytest_unclassified.las"
    try:
        _write_synthetic_las(tmp_las, x, y, z, classification=cls)
        bundle = _run_pipeline(
            ProcessRequest(dataset_id="custom_pytest_unclassified", force_recompute=True)
        )
        assert bundle.stand_summary.tree_count >= 1
        assert bundle.stand_summary.max_height_m >= 8.0
    finally:
        tmp_las.unlink(missing_ok=True)
        shutil.rmtree(PROCESSED_DATA_DIR / "custom_pytest_unclassified", ignore_errors=True)


def test_07_degenerate_collinear_and_too_few_points_aud03() -> None:
    # Collinear points should fall back cleanly to NearestNDInterpolator without QhullError
    x = np.linspace(-10.0, 10.0, 30)
    y = 2.0 * x  # strictly collinear!
    z = np.linspace(0.0, 1.0, 30)
    xyz = np.column_stack((x, y, z))
    cls = np.full(30, 2, dtype=np.int32)
    surfaces = build_dtm_dsm_chm(xyz, cls, grid_res=1.0)
    assert np.all(np.isfinite(surfaces.dtm))
    assert np.all(np.isfinite(surfaces.chm))

    # File with < 10 points must raise InvalidLidarDataError and HTTP 400
    tiny_las = RAW_DATA_DIR / "pytest_tiny.las"
    try:
        _write_synthetic_las(
            tiny_las,
            np.array([1.0, 2.0, 3.0, 4.0]),
            np.array([1.0, 2.0, 3.0, 4.0]),
            np.array([10.0, 10.0, 10.0, 10.0]),
        )
        with pytest.raises(InvalidLidarDataError):
            load_and_clean_lidar(tiny_las)

        client = TestClient(app)
        resp = client.post("/api/process", json={"dataset_id": "custom_pytest_tiny"})
        assert resp.status_code == 400
    finally:
        tiny_las.unlink(missing_ok=True)
        shutil.rmtree(PROCESSED_DATA_DIR / "custom_pytest_tiny", ignore_errors=True)


def test_08_zero_trees_high_threshold_edge_case_aud09() -> None:
    rng = np.random.default_rng(11)
    x = rng.uniform(500000.0, 500025.0, 400)
    y = rng.uniform(3800000.0, 3800025.0, 400)
    z = np.where(np.arange(400) < 250, 10.0, 13.5)  # max height ~3.5m
    cls = np.where(np.arange(400) < 250, 2, 5).astype(np.uint8)

    low_las = RAW_DATA_DIR / "pytest_low_scrub.las"
    try:
        _write_synthetic_las(low_las, x, y, z, classification=cls)
        bundle = _run_pipeline(
            ProcessRequest(
                dataset_id="custom_pytest_low_scrub",
                min_tree_height=12.0,
                force_recompute=True,
            )
        )
        assert bundle.stand_summary.tree_count == 0
        assert bundle.stand_summary.total_agb_kg == 0.0
        assert bundle.trees == []
        gj_path = PROCESSED_DATA_DIR / "custom_pytest_low_scrub" / bundle.exports.trees_geojson
        parsed = json.loads(gj_path.read_text(encoding="utf-8"))
        assert parsed["features"] == []
    finally:
        low_las.unlink(missing_ok=True)
        shutil.rmtree(PROCESSED_DATA_DIR / "custom_pytest_low_scrub", ignore_errors=True)


def test_09_export_path_traversal_rejected_aud06() -> None:
    client = TestClient(app)
    r1 = client.get("/api/exports/mixed_conifer/bad_digest/..%2F..%2Frequirements.txt")
    assert r1.status_code == 404
    r2 = client.get("/api/exports/mixed_conifer/bad_digest/../../requirements.txt")
    assert r2.status_code == 404


def test_10_diagonal_flight_strip_footprint_area_aud04() -> None:
    rng = np.random.default_rng(19)
    # Narrow 100m x 8m strip rotated 45 deg: bounding box is ~76m x 76m (~0.58 ha), real strip ~0.08-0.16 ha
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

    const_las = RAW_DATA_DIR / "pytest_const_int.las"
    try:
        _write_synthetic_las(const_las, x, y, z, classification=cls, intensity=const_int)
        cloud = load_and_clean_lidar(const_las)
        assert np.all(np.isfinite(cloud.intensity))
        assert np.allclose(cloud.intensity, 0.5)
    finally:
        const_las.unlink(missing_ok=True)


def test_12_fastapi_end_to_end_and_all_6_exports() -> None:
    client = TestClient(app)
    health = client.get("/api/health").json()
    assert health["status"] == "ok"
    assert health["storage_mode"] in {"file_store", "postgis+file_store"}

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

    # Verify GeoTIFF readability via rasterio
    chm_path = PROCESSED_DATA_DIR / "mixed_conifer" / payload["exports"]["chm_tif"]
    with rasterio.open(chm_path) as src:
        arr = src.read(1)
        assert arr.shape == (payload["surfaces"]["ny"], payload["surfaces"]["nx"])
        assert np.all(np.isfinite(arr))

    # Verify valid .laz upload works cleanly
    src_laz = RAW_DATA_DIR / "MixedConifer.laz"
    uploaded_path = RAW_DATA_DIR / "pytest_valid_upload.laz"
    try:
        with src_laz.open("rb") as f:
            r_up = client.post(
                "/api/upload",
                files={"file": ("pytest_valid_upload.laz", f, "application/octet-stream")},
            )
        assert r_up.status_code == 200
        assert r_up.json()["id"] == "custom_pytest_valid_upload"
    finally:
        uploaded_path.unlink(missing_ok=True)


class _FakeSpatialDB(SpatialDatabaseRepository):
    """In-memory stub verifying 3-layer dependency injection without a live Postgres server."""

    def __init__(self) -> None:
        self.saved: list[tuple[str, str, int]] = []

    @property
    def enabled(self) -> bool:
        return True

    def initialize(self) -> None:
        return None

    def close(self) -> None:
        return None

    def ping(self) -> bool:
        return True

    def upsert_dataset(self, info: DatasetInfo, source_kind: str, license_note: str = "") -> None:
        return None

    def save_pipeline_run(
        self,
        bundle: SceneBundleResponse,
        digest: str,
        filename: str,
        source_kind: str,
        file_size_kb: float,
    ) -> None:
        self.saved.append((bundle.metadata.dataset_id, digest, len(bundle.trees)))

    def list_runs(self, dataset_id: str | None = None, limit: int = 20) -> list[ProcessingRunRecord]:
        return [
            ProcessingRunRecord(
                dataset_id=ds,
                digest=dig,
                grid_res=0.5,
                min_tree_height=2.0,
                biome="conifer",
                wood_density=0.45,
                tree_count=tc,
                agb_ton_per_ha=218.74,
                aba_agb_ton_per_ha=163.80,
                total_carbon_ton=84.202,
                processing_time_ms=100.0,
                epsg="EPSG:32610",
                created_at="2026-12-26T15:30:00+00:00",
            )
            for ds, dig, tc in self.saved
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
        return [
            NearbyTreeRecord(
                dataset_id=dataset_id,
                digest=digest or "60bf619cd0e5f03e",
                tree_id=1,
                utm_x=utm_x,
                utm_y=utm_y,
                height_m=32.01,
                crown_diameter_m=11.03,
                dbh_cm=64.12,
                agb_kg=3961.41,
                carbon_kg=1861.86,
                distance_m=0.0,
            )
        ]


def test_13_three_layer_file_store_postgis_endpoints_return_503() -> None:
    assert isinstance(deps.get_spatial_db_repository(), NullSpatialDatabaseRepository)
    client = TestClient(app)
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json() == {
        "status": "ok",
        "storage_mode": "file_store",
        "database_connected": False,
    }
    assert client.get("/api/runs").status_code == 503
    assert (
        client.get("/api/trees/nearby?dataset_id=mixed_conifer&utm_x=481305&utm_y=3812966&radius_m=20").status_code
        == 503
    )


def test_14_postgis_wkt_builders_and_di_override() -> None:
    fake_db = _FakeSpatialDB()
    svc = ForestPipelineService(
        dataset_repo=get_dataset_repository(),
        artifact_repo=get_artifact_repository(),
        spatial_db_repo=fake_db,
    )
    bundle = svc.run_pipeline(
        ProcessRequest(dataset_id="mixed_conifer", force_recompute=True)
    )
    assert len(fake_db.saved) == 1
    assert fake_db.saved[0][2] == len(bundle.trees)

    t1 = bundle.trees[0]
    poly_wkt = build_crown_polygon_wkt(t1, bundle.metadata.origin_utm.x_center, bundle.metadata.origin_utm.y_center)
    hull_wkt = build_crown_polyhedral_wkt(
        t1,
        bundle.metadata.origin_utm.x_center,
        bundle.metadata.origin_utm.y_center,
        bundle.metadata.origin_utm.z_base,
    )
    assert poly_wkt.startswith("POLYGON((") and poly_wkt.endswith("))")
    assert hull_wkt is not None and hull_wkt.startswith("POLYHEDRALSURFACE Z (")

    app.dependency_overrides[get_forest_service] = lambda: svc
    try:
        client = TestClient(app)
        assert client.get("/api/health").json() == {
            "status": "ok",
            "storage_mode": "postgis+file_store",
            "database_connected": True,
        }
        runs = client.get("/api/runs").json()
        assert len(runs) == 1 and runs[0]["dataset_id"] == "mixed_conifer"
        nearby = client.get(
            "/api/trees/nearby?dataset_id=mixed_conifer&utm_x=481305&utm_y=3812966&radius_m=20"
        ).json()
        assert len(nearby) == 1 and nearby[0]["tree_id"] == 1
    finally:
        app.dependency_overrides.pop(get_forest_service, None)
        reset_dependencies()
