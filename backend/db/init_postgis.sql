-- PostgreSQL/PostGIS DB-only schema for Forest LiDAR GIS 3D (IE402 Topic #15 — Nhóm 15)
-- Stores raw .las/.laz bytes, gzipped scene bundle cache, GIS export artifacts,
-- spatial LoD 0 polygons / LoD 3 polyhedral crowns, and 10 m ABA biomass grid cells.
-- Idempotent: safe to run repeatedly on fresh or existing Supabase PostGIS 3.3+ databases.

CREATE EXTENSION IF NOT EXISTS postgis;

CREATE TABLE IF NOT EXISTS datasets (
    dataset_id      TEXT PRIMARY KEY,
    display_name    TEXT NOT NULL,
    filename        TEXT NOT NULL,
    description     TEXT NOT NULL DEFAULT '',
    file_size_kb    DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    source_kind     TEXT NOT NULL DEFAULT 'builtin' CHECK (source_kind IN ('builtin', 'upload')),
    license_note    TEXT NOT NULL DEFAULT '',
    content_sha256  CHAR(16) NOT NULL DEFAULT '',
    raw_bytes       BYTEA,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Idempotent upgrade columns for existing v2 deployments
ALTER TABLE datasets ADD COLUMN IF NOT EXISTS content_sha256 CHAR(16) NOT NULL DEFAULT '';
ALTER TABLE datasets ADD COLUMN IF NOT EXISTS raw_bytes BYTEA;

CREATE TABLE IF NOT EXISTS processing_runs (
    run_id              BIGSERIAL PRIMARY KEY,
    dataset_id          TEXT NOT NULL REFERENCES datasets (dataset_id) ON DELETE CASCADE,
    digest              CHAR(16) NOT NULL,
    grid_res            DOUBLE PRECISION NOT NULL,
    min_tree_height     DOUBLE PRECISION NOT NULL,
    biome               TEXT NOT NULL CHECK (biome IN ('conifer', 'tropical')),
    wood_density        DOUBLE PRECISION NOT NULL,
    max_render_points   INTEGER NOT NULL,
    epsg                TEXT NOT NULL DEFAULT 'EPSG:32610',
    origin_x_utm        DOUBLE PRECISION NOT NULL,
    origin_y_utm        DOUBLE PRECISION NOT NULL,
    z_base_utm          DOUBLE PRECISION NOT NULL,
    area_ha             DOUBLE PRECISION NOT NULL,
    point_count_raw     INTEGER NOT NULL,
    point_count_clean   INTEGER NOT NULL,
    point_count_render  INTEGER NOT NULL,
    tree_count          INTEGER NOT NULL,
    agb_ton_per_ha      DOUBLE PRECISION NOT NULL,
    aba_agb_ton_per_ha  DOUBLE PRECISION NOT NULL,
    total_carbon_ton    DOUBLE PRECISION NOT NULL,
    total_co2e_ton      DOUBLE PRECISION NOT NULL,
    processing_time_ms  DOUBLE PRECISION NOT NULL,
    bundle_rel_path     TEXT NOT NULL DEFAULT '',
    bundle_gz           BYTEA,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (dataset_id, digest)
);

ALTER TABLE processing_runs ALTER COLUMN bundle_rel_path SET DEFAULT '';
ALTER TABLE processing_runs ADD COLUMN IF NOT EXISTS bundle_gz BYTEA;

CREATE TABLE IF NOT EXISTS forest_tree (
    id                BIGSERIAL PRIMARY KEY,
    run_id            BIGINT NOT NULL REFERENCES processing_runs (run_id) ON DELETE CASCADE,
    dataset_id        TEXT NOT NULL,
    digest            CHAR(16) NOT NULL,
    tree_id           INTEGER NOT NULL,
    utm_x             DOUBLE PRECISION NOT NULL,
    utm_y             DOUBLE PRECISION NOT NULL,
    ground_z_m        DOUBLE PRECISION NOT NULL,
    height_m          DOUBLE PRECISION NOT NULL,
    crown_base_m      DOUBLE PRECISION NOT NULL,
    crown_area_m2     DOUBLE PRECISION NOT NULL,
    crown_diameter_m  DOUBLE PRECISION NOT NULL,
    crown_volume_m3   DOUBLE PRECISION NOT NULL,
    dbh_cm            DOUBLE PRECISION NOT NULL,
    agb_kg            DOUBLE PRECISION NOT NULL,
    carbon_kg         DOUBLE PRECISION NOT NULL,
    co2e_kg           DOUBLE PRECISION NOT NULL,
    point_count       INTEGER NOT NULL,
    crown_lod0        geometry(Polygon, 32610) NOT NULL,
    crown_lod3        geometry(PolyhedralSurfaceZ, 32610),
    UNIQUE (run_id, tree_id)
);

CREATE TABLE IF NOT EXISTS biomass_grid_cell (
    id                BIGSERIAL PRIMARY KEY,
    run_id            BIGINT NOT NULL REFERENCES processing_runs (run_id) ON DELETE CASCADE,
    dataset_id        TEXT NOT NULL,
    digest            CHAR(16) NOT NULL,
    ix                INTEGER NOT NULL,
    iy                INTEGER NOT NULL,
    cell_size_m       DOUBLE PRECISION NOT NULL,
    agb_ton_ha        DOUBLE PRECISION NOT NULL,
    chm_p95           DOUBLE PRECISION NOT NULL,
    canopy_cover_pct  DOUBLE PRECISION NOT NULL,
    tree_count        INTEGER NOT NULL,
    cell_geom         geometry(Polygon, 32610) NOT NULL,
    UNIQUE (run_id, ix, iy)
);

CREATE TABLE IF NOT EXISTS export_artifacts (
    artifact_id   BIGSERIAL PRIMARY KEY,
    run_id        BIGINT NOT NULL REFERENCES processing_runs (run_id) ON DELETE CASCADE,
    dataset_id    TEXT NOT NULL,
    digest        CHAR(16) NOT NULL,
    filename      TEXT NOT NULL,
    media_type    TEXT NOT NULL,
    size_bytes    INTEGER NOT NULL,
    content       BYTEA NOT NULL,
    UNIQUE (run_id, filename)
);

CREATE INDEX IF NOT EXISTS idx_runs_dataset_created
    ON processing_runs (dataset_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_forest_tree_run
    ON forest_tree (run_id);

CREATE INDEX IF NOT EXISTS idx_forest_tree_lod0_gist
    ON forest_tree USING GIST (crown_lod0);

CREATE INDEX IF NOT EXISTS idx_forest_tree_lod3_gist
    ON forest_tree USING GIST (crown_lod3);

CREATE INDEX IF NOT EXISTS idx_biomass_grid_run
    ON biomass_grid_cell (run_id);

CREATE INDEX IF NOT EXISTS idx_biomass_grid_geom_gist
    ON biomass_grid_cell USING GIST (cell_geom);

CREATE INDEX IF NOT EXISTS idx_export_artifacts_lookup
    ON export_artifacts (dataset_id, digest, filename);
