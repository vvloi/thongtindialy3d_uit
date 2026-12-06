import React, { useRef } from "react";
import {
  Database,
  Layers,
  RefreshCw,
  Scissors,
  Sliders,
  Trees,
  Upload,
} from "lucide-react";
import type {
  BiomeMode,
  DatasetInfo,
  LodMode,
  PointColorMode,
  ProcessRequest,
  SurfaceDisplayMode,
} from "../types/gis3d";

interface ControlPanelProps {
  datasets: DatasetInfo[];
  params: ProcessRequest;
  loading: boolean;
  onParamsChange: (next: ProcessRequest) => void;
  onRunProcess: (override?: ProcessRequest) => void;
  onUploadFile: (file: File) => void;

  showPointCloud: boolean;
  onTogglePointCloud: (v: boolean) => void;
  pointColorMode: PointColorMode;
  onPointColorModeChange: (m: PointColorMode) => void;
  pointSize: number;
  onPointSizeChange: (s: number) => void;

  dtmMode: SurfaceDisplayMode;
  onDtmModeChange: (m: SurfaceDisplayMode) => void;
  dsmMode: SurfaceDisplayMode;
  onDsmModeChange: (m: SurfaceDisplayMode) => void;

  showTrees: boolean;
  onToggleTrees: (v: boolean) => void;
  lodMode: LodMode;
  onLodModeChange: (m: LodMode) => void;
  onDistancePreset: (distM: number) => void;

  sliceRatio: number;
  onSliceRatioChange: (r: number) => void;
}

export const ControlPanel: React.FC<ControlPanelProps> = ({
  datasets,
  params,
  loading,
  onParamsChange,
  onRunProcess,
  onUploadFile,
  showPointCloud,
  onTogglePointCloud,
  pointColorMode,
  onPointColorModeChange,
  pointSize,
  onPointSizeChange,
  dtmMode,
  onDtmModeChange,
  dsmMode,
  onDsmModeChange,
  showTrees,
  onToggleTrees,
  lodMode,
  onLodModeChange,
  onDistancePreset,
  sliceRatio,
  onSliceRatioChange,
}) => {
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const handleBiomeChange = (biome: BiomeMode) => {
    const defaultDensity = biome === "tropical" ? 0.6 : 0.45;
    onParamsChange({ ...params, biome, wood_density: defaultDensity });
  };

  return (
    <aside className="sidebar-left">
      <div className="panel-card">
        <div className="panel-title">
          <Database size={13} />
          Dữ liệu LiDAR đầu vào
        </div>
        <div className="stack-sm">
          <select
            data-testid="select-dataset"
            className="input-select"
            value={params.dataset_id}
            onChange={(e) => {
              const next = { ...params, dataset_id: e.target.value };
              onParamsChange(next);
              onRunProcess(next);
            }}
          >
            {datasets.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name} ({d.file_size_kb} KB)
              </option>
            ))}
          </select>

          <input
            ref={fileInputRef}
            type="file"
            accept=".las,.laz"
            className="sr-only-input"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (file) onUploadFile(file);
              e.target.value = "";
            }}
          />
          <button
            type="button"
            className="btn-secondary"
            disabled={loading}
            onClick={() => fileInputRef.current?.click()}
          >
            <Upload size={12} />
            Tải lên file .LAS / .LAZ riêng
          </button>
        </div>
      </div>

      <div className="panel-card">
        <div className="panel-title">
          <Sliders size={13} />
          Tham số xử lý &amp; Sinh khối
        </div>
        <div className="stack-sm">
          <div>
            <div className="field-label">
              <span>Hệ sinh thái / Công thức AGB</span>
            </div>
            <div className="btn-group">
              <button
                type="button"
                data-testid="btn-biome-conifer"
                className={`btn-chip ${params.biome === "conifer" ? "active" : ""}`}
                onClick={() => handleBiomeChange("conifer")}
              >
                Lá kim (Jucker)
              </button>
              <button
                type="button"
                data-testid="btn-biome-tropical"
                className={`btn-chip ${params.biome === "tropical" ? "active" : ""}`}
                onClick={() => handleBiomeChange("tropical")}
              >
                Nhiệt đới (Chave)
              </button>
            </div>
          </div>

          <div>
            <div className="field-label">
              <span>Độ phân giải lưới bề mặt</span>
              <span className="mono">{params.grid_res} m</span>
            </div>
            <div className="btn-group">
              {[0.25, 0.5, 1.0].map((res) => (
                <button
                  key={res}
                  type="button"
                  data-testid={`btn-grid-res-${res}`}
                  className={`btn-chip ${params.grid_res === res ? "active" : ""}`}
                  onClick={() => onParamsChange({ ...params, grid_res: res })}
                >
                  {res} m
                </button>
              ))}
            </div>
          </div>

          <div>
            <div className="field-label">
              <span>Chiều cao cây tối thiểu</span>
              <span className="mono">{params.min_tree_height.toFixed(1)} m</span>
            </div>
            <input
              data-testid="slider-min-tree-height"
              type="range"
              className="range-input"
              min={1.0}
              max={6.0}
              step={0.5}
              value={params.min_tree_height}
              onChange={(e) =>
                onParamsChange({ ...params, min_tree_height: Number(e.target.value) })
              }
            />
          </div>

          <div>
            <div className="field-label">
              <span>Tỷ trọng gỗ khô (ρ)</span>
              <span className="mono">{params.wood_density.toFixed(2)} g/cm³</span>
            </div>
            <input
              data-testid="slider-wood-density"
              type="range"
              className="range-input"
              min={0.35}
              max={0.9}
              step={0.05}
              value={params.wood_density}
              onChange={(e) =>
                onParamsChange({ ...params, wood_density: Number(e.target.value) })
              }
            />
          </div>

          <button
            type="button"
            data-testid="btn-reprocess"
            className="btn-primary"
            disabled={loading}
            onClick={() => onRunProcess(params)}
          >
            <RefreshCw size={12} />
            {loading ? "Đang xử lý LiDAR..." : "Chạy lại Pipeline"}
          </button>
        </div>
      </div>

      <div className="panel-card">
        <div className="panel-title">
          <Layers size={13} />
          Mô hình Point Cloud &amp; Bề mặt
        </div>
        <div className="stack-sm">
          <label className="toggle-row">
            <span>Đám mây điểm (Point Cloud)</span>
            <input
              data-testid="toggle-pointcloud"
              type="checkbox"
              checked={showPointCloud}
              onChange={(e) => onTogglePointCloud(e.target.checked)}
            />
          </label>

          <div>
            <div className="field-label">
              <span>Bảng màu Point Cloud</span>
            </div>
            <select
              data-testid="select-pc-color"
              className="input-select"
              value={pointColorMode}
              onChange={(e) => onPointColorModeChange(e.target.value as PointColorMode)}
            >
              <option value="chm">Chiều cao tán (CHM)</option>
              <option value="elevation">Độ cao tuyệt đối (Z)</option>
              <option value="classification">Phân lớp ASPRS (Ground/Veg)</option>
              <option value="tree_id">Theo cá thể cây (Tree ID)</option>
              <option value="intensity">Cường độ phản xạ (Intensity)</option>
            </select>
          </div>

          <div>
            <div className="field-label">
              <span>Kích thước điểm</span>
              <span className="mono">{pointSize.toFixed(2)} m</span>
            </div>
            <input
              type="range"
              className="range-input"
              min={0.2}
              max={1.5}
              step={0.05}
              value={pointSize}
              onChange={(e) => onPointSizeChange(Number(e.target.value))}
            />
          </div>

          <div>
            <div className="field-label">
              <span>Địa hình DTM &amp; Đế địa chất 3D</span>
            </div>
            <div className="btn-group" data-testid="dtm-mode-group">
              {(["solid", "wireframe", "off"] as SurfaceDisplayMode[]).map((m) => (
                <button
                  key={m}
                  type="button"
                  data-testid={`btn-dtm-${m}`}
                  className={`btn-chip ${dtmMode === m ? "active" : ""}`}
                  onClick={() => onDtmModeChange(m)}
                >
                  {m === "solid" ? "Khối" : m === "wireframe" ? "Lưới TIN" : "Tắt"}
                </button>
              ))}
            </div>
          </div>

          <div>
            <div className="field-label">
              <span>Bề mặt đỉnh tán (DSM / CHM)</span>
            </div>
            <div className="btn-group" data-testid="dsm-mode-group">
              {(["off", "solid", "wireframe"] as SurfaceDisplayMode[]).map((m) => (
                <button
                  key={m}
                  type="button"
                  data-testid={`btn-dsm-${m}`}
                  className={`btn-chip ${dsmMode === m ? "active" : ""}`}
                  onClick={() => onDsmModeChange(m)}
                >
                  {m === "solid" ? "Phủ tán" : m === "wireframe" ? "Lưới TIN" : "Tắt"}
                </button>
              ))}
            </div>
          </div>
        </div>
      </div>

      <div className="panel-card">
        <div className="panel-title">
          <Trees size={13} />
          Mô hình Cây 3D &amp; Đa mức LOD
        </div>
        <div className="stack-sm">
          <label className="toggle-row">
            <span>Mô hình cây thực vật 3D</span>
            <input
              data-testid="toggle-trees"
              type="checkbox"
              checked={showTrees}
              onChange={(e) => onToggleTrees(e.target.checked)}
            />
          </label>

          <div>
            <div className="field-label">
              <span>Chế độ Level of Detail (LOD0–LOD3)</span>
            </div>
            <div className="lod-grid-5">
              <button
                type="button"
                data-testid="btn-lod-auto"
                className={`btn-chip ${lodMode === "auto" ? "active" : ""}`}
                onClick={() => onLodModeChange("auto")}
              >
                Auto
              </button>
              {([0, 1, 2, 3] as const).map((lvl) => (
                <button
                  key={lvl}
                  type="button"
                  data-testid={`btn-lod-${lvl}`}
                  className={`btn-chip ${lodMode === lvl ? "active" : ""}`}
                  onClick={() => onLodModeChange(lvl)}
                >
                  L{lvl}
                </button>
              ))}
            </div>
          </div>

          <div>
            <div className="field-label">
              <span>Khoảng cách Camera (Auto LOD)</span>
            </div>
            <div className="btn-group">
              {[38, 85, 165, 260].map((dist) => (
                <button
                  key={dist}
                  type="button"
                  className="btn-chip"
                  onClick={() => onDistancePreset(dist)}
                >
                  {dist}m
                </button>
              ))}
            </div>
          </div>

          <div>
            <div className="field-label">
              <span className="field-label-inline">
                <Scissors size={11} /> Mặt cắt dọc 3D (Cross-Section)
              </span>
              <span className="mono">{Math.round(sliceRatio * 100)}%</span>
            </div>
            <input
              data-testid="slider-cross-section"
              type="range"
              className="range-input"
              min={0.15}
              max={1.0}
              step={0.01}
              value={sliceRatio}
              onChange={(e) => onSliceRatioChange(Number(e.target.value))}
            />
          </div>
        </div>
      </div>
    </aside>
  );
};
