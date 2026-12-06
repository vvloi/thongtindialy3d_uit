import React from "react";
import { Crosshair, TreePine, X } from "lucide-react";
import type { OriginUTM, TreeFeature } from "../types/gis3d";

interface TreeInspectorCardProps {
  tree: TreeFeature;
  originUtm: OriginUTM;
  onFocusTree: (tree: TreeFeature) => void;
  onClose: () => void;
}

export const TreeInspectorCard: React.FC<TreeInspectorCardProps> = ({
  tree,
  originUtm,
  onFocusTree,
  onClose,
}) => {
  const lod3Tris = Math.round(tree.lod.lod3_mesh.faces.length / 3);
  return (
    <div data-testid="tree-inspector-card" className="hud-box inspector-card">
      <div className="inspector-header">
        <div className="inspector-title">
          <TreePine size={14} />
          Cá thể Cây #{tree.tree_id}
        </div>
        <div className="inspector-actions">
          <button
            type="button"
            className="btn-secondary btn-icon"
            onClick={() => onFocusTree(tree)}
            title="Zoom tới cây"
          >
            <Crosshair size={12} />
          </button>
          <button
            type="button"
            className="btn-secondary btn-icon"
            onClick={onClose}
            aria-label="Đóng thẻ cây"
          >
            <X size={12} />
          </button>
        </div>
      </div>

      <div className="inspector-grid">
        <div>
          <div className="inspector-key">Chiều cao (H)</div>
          <div className="mono hud-val-teal">{tree.height_m} m</div>
        </div>
        <div>
          <div className="inspector-key">Đường kính tán</div>
          <div className="mono inspector-val">{tree.crown_diameter_m} m</div>
        </div>
        <div>
          <div className="inspector-key">Diện tích tán (CA)</div>
          <div className="mono">{tree.crown_area_m2} m²</div>
        </div>
        <div>
          <div className="inspector-key">Thể tích tán (CV)</div>
          <div className="mono">{tree.crown_volume_m3} m³</div>
        </div>
        <div>
          <div className="inspector-key">DBH ước tính</div>
          <div className="mono inspector-val">{tree.dbh_cm} cm</div>
        </div>
        <div>
          <div className="inspector-key">Sinh khối (AGB)</div>
          <div className="mono inspector-val-accent">{tree.agb_kg} kg</div>
        </div>
        <div>
          <div className="inspector-key">Carbon tích lũy</div>
          <div className="mono hud-val-cyan">{tree.carbon_kg} kg C</div>
        </div>
        <div>
          <div className="inspector-key">CO₂ hấp thụ</div>
          <div className="mono">{tree.co2e_kg} kg</div>
        </div>
      </div>

      <div className="mono inspector-footer">
        UTM: E {(originUtm.x_center + tree.x).toFixed(1)}, N{" "}
        {(originUtm.y_center + tree.y).toFixed(1)}
        <br />
        LiDAR Points: {tree.point_count} | Hull: {lod3Tris} tris + ez-tree
      </div>
    </div>
  );
};
