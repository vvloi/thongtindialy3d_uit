export interface DatasetInfo {
  id: string;
  name: string;
  description: string;
  filename: string;
  file_size_kb: number;
}

export type BiomeMode = "conifer" | "tropical";

export interface ProcessRequest {
  dataset_id: string;
  grid_res: number;
  min_tree_height: number;
  biome: BiomeMode;
  wood_density: number;
  max_render_points: number;
  force_recompute: boolean;
}

export interface OriginUTM {
  x_center: number;
  y_center: number;
  z_base: number;
  epsg: string;
}

export interface BoundsLocal {
  x_min: number;
  x_max: number;
  y_min: number;
  y_max: number;
  z_min: number;
  z_max: number;
}

export interface SceneMetadata {
  dataset_id: string;
  dataset_name: string;
  origin_utm: OriginUTM;
  bounds_local: BoundsLocal;
  point_count_raw: number;
  point_count_clean: number;
  point_count_render: number;
  area_ha: number;
  processing_time_ms: number;
  params: ProcessRequest;
}

export interface StandSummary {
  tree_count: number;
  stem_density_per_ha: number;
  mean_height_m: number;
  max_height_m: number;
  loreys_height_m: number;
  mean_dbh_cm: number;
  canopy_cover_pct: number;
  total_agb_kg: number;
  agb_ton_per_ha: number;
  aba_agb_ton_per_ha: number;
  total_carbon_ton: number;
  carbon_ton_per_ha: number;
  total_co2e_ton: number;
}

export interface SurfacesData {
  nx: number;
  ny: number;
  grid_res: number;
  x_min: number;
  y_min: number;
  dtm: number[];
  dsm: number[];
  chm: number[];
}

export interface PointCloudData {
  count: number;
  positions: number[];
  z_norm: number[];
  classification: number[];
  intensity: number[];
  tree_ids: number[];
}

export interface Lod2Params {
  trunk_radius: number;
  crown_base_m: number;
  crown_radius: number;
  crown_shape: "cone" | "ellipsoid";
}

export interface Lod3Mesh {
  vertices: number[];
  faces: number[];
}

export interface TreeLodGeometry {
  lod0_polygon: Array<[number, number]>;
  lod2_params: Lod2Params;
  lod3_mesh: Lod3Mesh;
}

export interface TreeFeature {
  tree_id: number;
  x: number;
  y: number;
  z_base: number;
  top_z: number;
  height_m: number;
  crown_base_m: number;
  crown_area_m2: number;
  crown_diameter_m: number;
  crown_volume_m3: number;
  dbh_cm: number;
  agb_kg: number;
  carbon_kg: number;
  co2e_kg: number;
  point_count: number;
  lod: TreeLodGeometry;
}

export interface BiomassGridCell {
  ix: number;
  iy: number;
  x_center: number;
  y_center: number;
  agb_ton_ha: number;
  chm_p95: number;
  canopy_cover_pct: number;
  tree_count: number;
}

export interface BiomassGrid {
  cell_size: number;
  nx: number;
  ny: number;
  x_min: number;
  y_min: number;
  cells: BiomassGridCell[];
}

export interface ExportFiles {
  dtm_tif: string;
  dsm_tif: string;
  chm_tif: string;
  trees_geojson: string;
  biomass_grid_geojson: string;
  inventory_csv: string;
}

export interface SceneBundleResponse {
  metadata: SceneMetadata;
  stand_summary: StandSummary;
  surfaces: SurfacesData;
  point_cloud: PointCloudData;
  trees: TreeFeature[];
  biomass_grid: BiomassGrid;
  exports: ExportFiles;
}

export type PointColorMode = "chm" | "elevation" | "classification" | "intensity" | "tree_id";
export type LodMode = "auto" | 0 | 1 | 2 | 3;
export type SurfaceDisplayMode = "solid" | "wireframe" | "off";
export type EnvironmentMode = "sky" | "studio";

export interface TelemetryHudState {
  fps: number;
  totalTriangles: number;
  pointCountRendered: number;
  lodCounts: [number, number, number, number];
  cameraDistance: number;
  cameraX: number;
  cameraY: number;
  cameraTargetX: number;
  cameraTargetY: number;
  hoverLocal: { x: number; y: number; z: number } | null;
}
