import React, { useEffect, useRef, useState } from "react";
import { Map as MapIcon } from "lucide-react";
import type { SceneBundleResponse, TelemetryHudState, TreeFeature } from "../types/gis3d";
import { BIOMASS_STOPS, CHM_STOPS, rgbToCss, sampleStopRamp } from "../utils/colorRamps";

interface Map2DPanelProps {
  bundle: SceneBundleResponse;
  hud: TelemetryHudState;
  selectedTree: TreeFeature | null;
  onFocusXY: (x: number, y: number) => void;
  onSelectTree: (tree: TreeFeature | null) => void;
}

type Map2DMode = "chm" | "biomass";

export const Map2DPanel: React.FC<Map2DPanelProps> = ({
  bundle,
  hud,
  selectedTree,
  onFocusXY,
  onSelectTree,
}) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [mode, setMode] = useState<Map2DMode>("chm");

  const { surfaces, trees, biomass_grid } = bundle;
  const xMin = surfaces.x_min;
  const yMin = surfaces.y_min;
  const xSpan = surfaces.nx * surfaces.grid_res;
  const ySpan = surfaces.ny * surfaces.grid_res;

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const W = canvas.width;
    const H = canvas.height;
    ctx.fillStyle = "#0a0f18";
    ctx.fillRect(0, 0, W, H);

    const pad = 10;
    const drawW = W - pad * 2;
    const drawH = H - pad * 2;
    const scale = Math.min(drawW / Math.max(1, xSpan), drawH / Math.max(1, ySpan));
    const offsetX = pad + (drawW - xSpan * scale) * 0.5;
    const offsetY = pad + (drawH - ySpan * scale) * 0.5;

    const toPx = (wx: number, wy: number): [number, number] => [
      offsetX + (wx - xMin) * scale,
      offsetY + (ySpan - (wy - yMin)) * scale,
    ];

    if (mode === "chm") {
      const offscreen = document.createElement("canvas");
      offscreen.width = surfaces.nx;
      offscreen.height = surfaces.ny;
      const octx = offscreen.getContext("2d");
      if (octx) {
        let maxChm = 1;
        for (let i = 0; i < surfaces.chm.length; i++) {
          if (surfaces.chm[i] > maxChm) maxChm = surfaces.chm[i];
        }
        const img = octx.createImageData(surfaces.nx, surfaces.ny);
        for (let iy = 0; iy < surfaces.ny; iy++) {
          const srcY = surfaces.ny - 1 - iy;
          for (let ix = 0; ix < surfaces.nx; ix++) {
            const val = surfaces.chm[srcY * surfaces.nx + ix];
            const rgb = sampleStopRamp(CHM_STOPS, val / maxChm);
            const p = (iy * surfaces.nx + ix) * 4;
            img.data[p] = Math.round(rgb[0] * 255);
            img.data[p + 1] = Math.round(rgb[1] * 255);
            img.data[p + 2] = Math.round(rgb[2] * 255);
            img.data[p + 3] = 255;
          }
        }
        octx.putImageData(img, 0, 0);
        ctx.imageSmoothingEnabled = false;
        ctx.drawImage(offscreen, offsetX, offsetY, xSpan * scale, ySpan * scale);
      }
    } else {
      let maxAgb = 1;
      for (const c of biomass_grid.cells) {
        if (c.agb_ton_ha > maxAgb) maxAgb = c.agb_ton_ha;
      }
      const half = biomass_grid.cell_size * 0.5;
      for (const c of biomass_grid.cells) {
        const [px0, py0] = toPx(c.x_center - half, c.y_center + half);
        const [px1, py1] = toPx(c.x_center + half, c.y_center - half);
        ctx.fillStyle = rgbToCss(sampleStopRamp(BIOMASS_STOPS, c.agb_ton_ha / maxAgb));
        ctx.fillRect(px0, py0, Math.max(1, px1 - px0 - 1), Math.max(1, py1 - py0 - 1));
        if (px1 - px0 >= 28 && py1 - py0 >= 18) {
          ctx.fillStyle = "rgba(255,255,255,0.86)";
          ctx.font = "9px monospace";
          ctx.textAlign = "center";
          ctx.fillText(
            String(Math.round(c.agb_ton_ha)),
            (px0 + px1) * 0.5,
            (py0 + py1) * 0.5 + 3
          );
        }
      }
    }

    // Draw LOD0 tree crown outlines
    for (const t of trees) {
      const poly = t.lod.lod0_polygon;
      if (poly.length < 3) continue;
      const isSel = selectedTree?.tree_id === t.tree_id;
      ctx.beginPath();
      const [sx, sy] = toPx(poly[0][0], poly[0][1]);
      ctx.moveTo(sx, sy);
      for (let i = 1; i < poly.length; i++) {
        const [px, py] = toPx(poly[i][0], poly[i][1]);
        ctx.lineTo(px, py);
      }
      ctx.closePath();
      ctx.strokeStyle = isSel ? "#2dd4bf" : "rgba(255,255,255,0.32)";
      ctx.lineWidth = isSel ? 2.0 : 0.75;
      if (isSel) {
        ctx.fillStyle = "rgba(45, 212, 191, 0.24)";
        ctx.fill();
      }
      ctx.stroke();
    }

    // Draw live 3D camera frustum / position
    const [camPx, camPy] = toPx(hud.cameraX, hud.cameraY);
    const [tgtPx, tgtPy] = toPx(hud.cameraTargetX, hud.cameraTargetY);
    const angle = Math.atan2(tgtPy - camPy, tgtPx - camPx);
    ctx.save();
    ctx.beginPath();
    ctx.moveTo(camPx, camPy);
    ctx.arc(camPx, camPy, 24, angle - 0.34, angle + 0.34);
    ctx.closePath();
    ctx.fillStyle = "rgba(45, 212, 191, 0.22)";
    ctx.fill();

    ctx.beginPath();
    ctx.arc(tgtPx, tgtPy, 3.2, 0, Math.PI * 2);
    ctx.fillStyle = "#5eead4";
    ctx.fill();

    ctx.beginPath();
    ctx.arc(camPx, camPy, 4.2, 0, Math.PI * 2);
    ctx.fillStyle = "#38bdf8";
    ctx.fill();
    ctx.strokeStyle = "#0a0f18";
    ctx.lineWidth = 1.4;
    ctx.stroke();
    ctx.restore();
  }, [bundle, hud, mode, selectedTree, surfaces, trees, biomass_grid, xMin, yMin, xSpan, ySpan]);

  const handleCanvasClick = (e: React.MouseEvent<HTMLCanvasElement>) => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const rect = canvas.getBoundingClientRect();
    const cx = ((e.clientX - rect.left) / rect.width) * canvas.width;
    const cy = ((e.clientY - rect.top) / rect.height) * canvas.height;

    const pad = 10;
    const drawW = canvas.width - pad * 2;
    const drawH = canvas.height - pad * 2;
    const scale = Math.min(drawW / Math.max(1, xSpan), drawH / Math.max(1, ySpan));
    const offsetX = pad + (drawW - xSpan * scale) * 0.5;
    const offsetY = pad + (drawH - ySpan * scale) * 0.5;

    const wx = xMin + (cx - offsetX) / scale;
    const wy = yMin + ySpan - (cy - offsetY) / scale;
    onFocusXY(wx, wy);

    let best: TreeFeature | null = null;
    let bestDist = Infinity;
    for (const t of trees) {
      const d = Math.hypot(t.x - wx, t.y - wy);
      if (d < Math.max(2.0, t.crown_diameter_m * 0.7) && d < bestDist) {
        best = t;
        bestDist = d;
      }
    }
    if (best) onSelectTree(best);
  };

  return (
    <div className="panel-card" data-testid="map-2d-panel">
      <div className="panel-header-row">
        <div className="panel-title">
          <MapIcon size={13} />
          Bản đồ GIS 2D đồng bộ
        </div>
        <div className="btn-group btn-group-compact">
          <button
            type="button"
            data-testid="btn-map2d-chm"
            className={`btn-chip ${mode === "chm" ? "active" : ""}`}
            onClick={() => setMode("chm")}
          >
            CHM
          </button>
          <button
            type="button"
            data-testid="btn-map2d-biomass"
            className={`btn-chip ${mode === "biomass" ? "active" : ""}`}
            onClick={() => setMode("biomass")}
          >
            Sinh khối
          </button>
        </div>
      </div>

      <canvas
        ref={canvasRef}
        width={356}
        height={212}
        onClick={handleCanvasClick}
        className="map2d-canvas"
      />
      <div className="map2d-caption">
        Click vào bản đồ để chuyển góc nhìn 3D hoặc chọn cá thể cây.
      </div>
    </div>
  );
};
