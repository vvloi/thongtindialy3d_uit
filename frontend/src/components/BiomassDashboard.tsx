import React, { useMemo } from "react";
import { BarChart3, Download, Leaf } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { getExportDownloadUrl } from "../services/api";
import type { SceneBundleResponse, TreeFeature } from "../types/gis3d";

interface BiomassDashboardProps {
  bundle: SceneBundleResponse;
  selectedTree: TreeFeature | null;
  onSelectTree: (tree: TreeFeature) => void;
}

const CHART_TICK = { fill: "#94a3b8", fontSize: 10 };
const CHART_TOOLTIP = {
  background: "#0c1118",
  border: "1px solid rgba(148, 163, 184, 0.28)",
  fontSize: 11,
};

export const BiomassDashboard: React.FC<BiomassDashboardProps> = ({
  bundle,
  selectedTree,
  onSelectTree,
}) => {
  const { stand_summary, trees, exports: expFiles, metadata } = bundle;

  const heightBins = useMemo(() => {
    const bins = [
      { label: "2–8m", min: 0, max: 8, count: 0 },
      { label: "8–14m", min: 8, max: 14, count: 0 },
      { label: "14–20m", min: 14, max: 20, count: 0 },
      { label: "20–26m", min: 20, max: 26, count: 0 },
      { label: ">26m", min: 26, max: 200, count: 0 },
    ];
    for (const t of trees) {
      const b = bins.find((bin) => t.height_m >= bin.min && t.height_m < bin.max);
      if (b) b.count++;
    }
    return bins;
  }, [trees]);

  const scatterData = useMemo(
    () =>
      trees.slice(0, 250).map((t) => ({
        h: t.height_m,
        agb: t.agb_kg,
        id: t.tree_id,
      })),
    [trees]
  );

  const topTrees = useMemo(
    () => [...trees].sort((a, b) => b.agb_kg - a.agb_kg).slice(0, 8),
    [trees]
  );

  const exportList: Array<[string, string]> = [
    ["DTM (.tif)", expFiles.dtm_tif],
    ["DSM (.tif)", expFiles.dsm_tif],
    ["CHM (.tif)", expFiles.chm_tif],
    ["Tán LOD0 (.geojson)", expFiles.trees_geojson],
    ["Lưới AGB (.geojson)", expFiles.biomass_grid_geojson],
    ["Kiểm kê (.csv)", expFiles.inventory_csv],
  ];

  return (
    <div className="stack-md">
      <div className="panel-card" data-testid="biomass-kpi-panel">
        <div className="panel-title">
          <Leaf size={13} />
          Trữ lượng Sinh khối &amp; Carbon
        </div>
        <div className="kpi-grid">
          <div className="kpi-card">
            <div className="kpi-label">Số cây tách được</div>
            <div className="kpi-value mono kpi-value-teal" data-testid="kpi-tree-count">
              {stand_summary.tree_count}
            </div>
            <div className="kpi-sub">
              {stand_summary.stem_density_per_ha} cây/ha ({metadata.area_ha} ha)
            </div>
          </div>

          <div className="kpi-card">
            <div className="kpi-label">Sinh khối AGB (Cá thể)</div>
            <div className="kpi-value mono kpi-value-amber" data-testid="kpi-agb-ha">
              {stand_summary.agb_ton_per_ha} tấn/ha
            </div>
            <div className="kpi-sub">
              ABA lưới 10m: {stand_summary.aba_agb_ton_per_ha} tấn/ha
            </div>
          </div>

          <div className="kpi-card">
            <div className="kpi-label">Trữ lượng Carbon</div>
            <div className="kpi-value mono">{stand_summary.carbon_ton_per_ha} tấn C/ha</div>
            <div className="kpi-sub">Tổng: {stand_summary.total_carbon_ton} tấn C</div>
          </div>

          <div className="kpi-card">
            <div className="kpi-label">CO₂ hấp thụ tương đương</div>
            <div className="kpi-value mono">{stand_summary.total_co2e_ton} tấn</div>
            <div className="kpi-sub">
              H max: {stand_summary.max_height_m}m · Lorey: {stand_summary.loreys_height_m}m
            </div>
          </div>
        </div>
      </div>

      <div className="panel-card">
        <div className="panel-title">
          <BarChart3 size={13} />
          Phân bố Chiều cao &amp; Sinh khối
        </div>
        <div className="chart-box-bar">
          <ResponsiveContainer>
            <BarChart data={heightBins} margin={{ top: 4, right: 8, left: -20, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
              <XAxis dataKey="label" tick={CHART_TICK} />
              <YAxis tick={CHART_TICK} />
              <Tooltip contentStyle={CHART_TOOLTIP} />
              <Bar
                dataKey="count"
                name="Số cây"
                fill="#14b8a6"
                radius={[2, 2, 0, 0]}
                isAnimationActive={false}
              />
            </BarChart>
          </ResponsiveContainer>
        </div>

        <div className="chart-sublabel">
          Tương quan Chiều cao H (m) – Sinh khối AGB (kg/cây)
        </div>
        <div className="chart-box-scatter">
          <ResponsiveContainer>
            <ScatterChart margin={{ top: 4, right: 10, left: -14, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.12)" />
              <XAxis type="number" dataKey="h" name="H (m)" tick={CHART_TICK} />
              <YAxis type="number" dataKey="agb" name="AGB (kg)" tick={CHART_TICK} />
              <Tooltip contentStyle={CHART_TOOLTIP} />
              <Scatter data={scatterData} fill="#eab308" isAnimationActive={false} />
            </ScatterChart>
          </ResponsiveContainer>
        </div>
      </div>

      <div className="panel-card">
        <div className="panel-title">Top cây sinh khối cao nhất</div>
        {topTrees.length === 0 ? (
          <div data-testid="empty-trees-notice" className="empty-notice">
            Không có cây nào vượt ngưỡng chiều cao tối thiểu hiện tại.
          </div>
        ) : (
          <div className="table-scroll">
            <table data-testid="top-trees-table" className="data-table">
              <thead>
                <tr>
                  <th>ID</th>
                  <th>H (m)</th>
                  <th>DBH (cm)</th>
                  <th>AGB (kg)</th>
                </tr>
              </thead>
              <tbody>
                {topTrees.map((t) => {
                  const isSel = selectedTree?.tree_id === t.tree_id;
                  return (
                    <tr
                      key={t.tree_id}
                      data-testid={`top-tree-row-${t.tree_id}`}
                      className={isSel ? "selected" : ""}
                      onClick={() => onSelectTree(t)}
                    >
                      <td className="mono cell-id">#{t.tree_id}</td>
                      <td className="mono">{t.height_m}</td>
                      <td className="mono">{t.dbh_cm}</td>
                      <td className="mono cell-agb">{t.agb_kg}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="panel-card" data-testid="gis-exports-panel">
        <div className="panel-title">
          <Download size={13} />
          Xuất dữ liệu chuẩn GIS (QGIS / ArcGIS)
        </div>
        <div className="exports-grid">
          {exportList.map(([label, relPath]) => {
            const baseName = relPath.split("/").pop() || relPath;
            return (
              <a
                key={baseName}
                href={getExportDownloadUrl(metadata.dataset_id, relPath)}
                download={baseName}
                className="btn-secondary"
                data-testid={`export-link-${baseName}`}
              >
                <Download size={11} />
                {label}
              </a>
            );
          })}
        </div>
      </div>
    </div>
  );
};
