import React from "react";
import { Camera, Moon, RotateCcw, Sun } from "lucide-react";
import type {
  EnvironmentMode,
  LodMode,
  OriginUTM,
  PointColorMode,
  TelemetryHudState,
} from "../types/gis3d";

interface LodTelemetryHudProps {
  hud: TelemetryHudState;
  lodMode: LodMode;
  pointColorMode: PointColorMode;
  envMode: EnvironmentMode;
  originUtm: OriginUTM;
  onEnvModeChange: (mode: EnvironmentMode) => void;
  onResetCamera: () => void;
  onSnapshot: () => void;
}

const COLOR_LEGENDS: Record<
  PointColorMode,
  { title: string; items: Array<[string, string]> }
> = {
  chm: {
    title: "CHM (m)",
    items: [
      ["swatch-chm-0", "0m"],
      ["swatch-chm-1", "Thấp"],
      ["swatch-chm-2", "Giữa"],
      ["swatch-chm-3", "Đỉnh"],
    ],
  },
  elevation: {
    title: "Độ cao Z",
    items: [
      ["swatch-elev-0", "Thấp"],
      ["swatch-elev-1", "Trung"],
      ["swatch-elev-2", "Cao"],
      ["swatch-elev-3", "Đỉnh"],
    ],
  },
  classification: {
    title: "ASPRS Class",
    items: [
      ["swatch-cls-2", "2: Đất"],
      ["swatch-cls-1", "1: Tán"],
      ["swatch-cls-veg", "3-5: Cây"],
      ["swatch-cls-11", "11: Khác"],
    ],
  },
  tree_id: {
    title: "Cá thể cây",
    items: [
      ["swatch-tree-bg", "Nền"],
      ["swatch-tree-a", "Cây A"],
      ["swatch-tree-b", "Cây B"],
      ["swatch-tree-c", "Cây C"],
    ],
  },
  intensity: {
    title: "Phản xạ",
    items: [
      ["swatch-int-0", "Thấp"],
      ["swatch-int-1", "Vừa"],
      ["swatch-int-2", "Mạnh"],
    ],
  },
};

export const LodTelemetryHud: React.FC<LodTelemetryHudProps> = ({
  hud,
  lodMode,
  pointColorMode,
  envMode,
  originUtm,
  onEnvModeChange,
  onResetCamera,
  onSnapshot,
}) => {
  const legend = COLOR_LEGENDS[pointColorMode];
  const utmX = hud.hoverLocal ? (originUtm.x_center + hud.hoverLocal.x).toFixed(1) : "—";
  const utmY = hud.hoverLocal ? (originUtm.y_center + hud.hoverLocal.y).toFixed(1) : "—";
  const utmZ = hud.hoverLocal ? (originUtm.z_base + hud.hoverLocal.z).toFixed(1) : "—";

  return (
    <>
      <div className="hud-overlay-top">
        <div className="hud-box" data-testid="hud-telemetry">
          <div className="hud-metrics-row">
            <div>
              <span className="hud-metric-label">FPS: </span>
              <span className="mono hud-val-teal">{hud.fps}</span>
            </div>
            <div>
              <span className="hud-metric-label">Triangles: </span>
              <span className="mono hud-val-cyan" data-testid="hud-triangles">
                {hud.totalTriangles.toLocaleString("en-US")}
              </span>
            </div>
            <div>
              <span className="hud-metric-label">Points: </span>
              <span className="mono hud-val-bright">
                {hud.pointCountRendered.toLocaleString("en-US")}
              </span>
            </div>
            <div>
              <span className="hud-metric-label">Dist: </span>
              <span className="mono">{hud.cameraDistance} m</span>
            </div>
          </div>

          <div data-testid="hud-lod-counts" className="hud-lod-row">
            <span className="hud-metric-label">
              LOD ({lodMode === "auto" ? "Auto" : `Khóa LOD${lodMode}`}):
            </span>
            {([0, 1, 2, 3] as const).map((lvl) => (
              <span
                key={lvl}
                className={`mono lod-tag ${hud.lodCounts[lvl] > 0 ? "populated" : ""}`}
              >
                L{lvl}: {hud.lodCounts[lvl]}
              </span>
            ))}
          </div>
        </div>

        <div className="hud-box hud-toolbar">
          <button
            type="button"
            data-testid="btn-env-sky"
            className={`btn-secondary ${envMode === "sky" ? "active" : ""}`}
            onClick={() => onEnvModeChange("sky")}
            title="Nền bầu trời khí quyển 3D"
          >
            <Sun size={11} />
            Vòm trời
          </button>
          <button
            type="button"
            data-testid="btn-env-studio"
            className={`btn-secondary ${envMode === "studio" ? "active" : ""}`}
            onClick={() => onEnvModeChange("studio")}
            title="Nền Studio GIS tối"
          >
            <Moon size={11} />
            Studio tối
          </button>
          <button
            type="button"
            className="btn-secondary"
            onClick={onResetCamera}
            title="Đặt lại góc nhìn"
          >
            <RotateCcw size={11} />
            Reset View
          </button>
          <button
            type="button"
            className="btn-secondary"
            onClick={onSnapshot}
            title="Lưu ảnh 3D PNG"
          >
            <Camera size={11} />
            Chụp 3D
          </button>
        </div>
      </div>

      <div className="hud-overlay-bottom">
        <div className="hud-box">
          <div className="legend-title">{legend.title}</div>
          <div className="legend-items">
            {legend.items.map(([swatchCls, label]) => (
              <div key={label} className="legend-item">
                <span className={`legend-swatch ${swatchCls}`} />
                <span>{label}</span>
              </div>
            ))}
          </div>
        </div>

        <div className="hud-box mono hud-coords">
          {originUtm.epsg} | E: {utmX}m | N: {utmY}m | Z: {utmZ}m
        </div>
      </div>
    </>
  );
};
