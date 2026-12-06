import React, { useCallback, useEffect, useRef, useState } from "react";
import { PanelLeft, PanelRight, Trees } from "lucide-react";
import { BiomassDashboard } from "./components/BiomassDashboard";
import { ControlPanel } from "./components/ControlPanel";
import { LodTelemetryHud } from "./components/LodTelemetryHud";
import { Map2DPanel } from "./components/Map2DPanel";
import { TreeInspectorCard } from "./components/TreeInspectorCard";
import { fetchDatasets, processDataset, uploadLidarFile } from "./services/api";
import { ForestSceneManager } from "./three/ForestSceneManager";
import type {
  DatasetInfo,
  EnvironmentMode,
  LodMode,
  PointColorMode,
  ProcessRequest,
  SceneBundleResponse,
  SurfaceDisplayMode,
  TelemetryHudState,
  TreeFeature,
} from "./types/gis3d";

const INITIAL_HUD: TelemetryHudState = {
  fps: 60,
  totalTriangles: 0,
  pointCountRendered: 0,
  lodCounts: [0, 0, 0, 0],
  cameraDistance: 120,
  cameraX: 0,
  cameraY: 0,
  cameraTargetX: 0,
  cameraTargetY: 0,
  hoverLocal: null,
};

export const App: React.FC = () => {
  const viewportHostRef = useRef<HTMLDivElement | null>(null);
  const sceneRef = useRef<ForestSceneManager | null>(null);
  const abortControllerRef = useRef<AbortController | null>(null);
  const requestSeqRef = useRef(0);

  const [datasets, setDatasets] = useState<DatasetInfo[]>([]);
  const [params, setParams] = useState<ProcessRequest>({
    dataset_id: "mixed_conifer",
    grid_res: 0.5,
    min_tree_height: 2.0,
    biome: "conifer",
    wood_density: 0.45,
    max_render_points: 80000,
    force_recompute: false,
  });

  const [bundle, setBundle] = useState<SceneBundleResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Workspace layout & 3D environment states
  const [showLeftDock, setShowLeftDock] = useState(true);
  const [showRightDock, setShowRightDock] = useState(true);
  const [envMode, setEnvMode] = useState<EnvironmentMode>("sky");

  // Layer states
  const [showPointCloud, setShowPointCloud] = useState(true);
  const [pointColorMode, setPointColorMode] = useState<PointColorMode>("chm");
  const [pointSize, setPointSize] = useState(0.55);
  const [dtmMode, setDtmMode] = useState<SurfaceDisplayMode>("solid");
  const [dsmMode, setDsmMode] = useState<SurfaceDisplayMode>("off");
  const [showTrees, setShowTrees] = useState(true);
  const [lodMode, setLodMode] = useState<LodMode>("auto");
  const [sliceRatio, setSliceRatio] = useState(1.0);

  const layerStateRef = useRef({
    pointColorMode,
    pointSize,
    showPointCloud,
    dtmMode,
    dsmMode,
    showTrees,
    lodMode,
    sliceRatio,
  });
  layerStateRef.current = {
    pointColorMode,
    pointSize,
    showPointCloud,
    dtmMode,
    dsmMode,
    showTrees,
    lodMode,
    sliceRatio,
  };

  const [hud, setHud] = useState<TelemetryHudState>(INITIAL_HUD);
  const [selectedTree, setSelectedTree] = useState<TreeFeature | null>(null);

  useEffect(() => {
    const host = viewportHostRef.current;
    if (!host) return;
    const manager = new ForestSceneManager(host, {
      onTelemetry: (nextHud) => setHud(nextHud),
      onSelectTree: (tree) => setSelectedTree(tree),
    });
    sceneRef.current = manager;
    (window as unknown as { __forestScene?: ForestSceneManager }).__forestScene = manager;
    return () => {
      abortControllerRef.current?.abort();
      delete (window as unknown as { __forestScene?: ForestSceneManager }).__forestScene;
      manager.dispose();
      sceneRef.current = null;
    };
  }, []);

  const runProcess = useCallback(async (reqToRun: ProcessRequest) => {
    abortControllerRef.current?.abort();
    const controller = new AbortController();
    abortControllerRef.current = controller;
    const reqId = ++requestSeqRef.current;

    setLoading(true);
    sceneRef.current?.setRenderingPaused(true);
    setErrorMsg(null);
    try {
      const res = await processDataset(reqToRun, controller.signal);
      if (reqId !== requestSeqRef.current) return;
      setBundle(res);
      setSelectedTree(null);
      sceneRef.current?.loadBundle(res, layerStateRef.current);
    } catch (err) {
      if (err instanceof DOMException && err.name === "AbortError") return;
      if (reqId !== requestSeqRef.current) return;
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      if (reqId === requestSeqRef.current) {
        sceneRef.current?.setRenderingPaused(false);
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const list = await fetchDatasets();
        if (!active) return;
        setDatasets(list);
        const firstId = list.find((d) => d.id === "mixed_conifer")?.id ?? list[0]?.id;
        if (firstId) {
          const initReq = { ...params, dataset_id: firstId };
          setParams(initReq);
          await runProcess(initReq);
        }
      } catch (err) {
        if (active) setErrorMsg(err instanceof Error ? err.message : String(err));
        setLoading(false);
      }
    })();
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleUploadFile = async (file: File) => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const uploaded = await uploadLidarFile(file);
      const refreshed = await fetchDatasets();
      setDatasets(refreshed);
      const nextReq = { ...params, dataset_id: uploaded.id };
      setParams(nextReq);
      await runProcess(nextReq);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
      setLoading(false);
    }
  };

  const handleSelectTree = (tree: TreeFeature | null) => {
    setSelectedTree(tree);
    sceneRef.current?.selectTree(tree);
  };

  const handleFocusTree = (tree: TreeFeature) => {
    sceneRef.current?.focusOnXY(tree.x, tree.y);
    sceneRef.current?.setCameraDistancePreset(36);
  };

  const handleSnapshot = () => {
    const dataUrl = sceneRef.current?.captureSnapshotDataUrl();
    if (!dataUrl) return;
    const link = document.createElement("a");
    link.href = dataUrl;
    link.download = `forest_gis3d_${params.dataset_id}.png`;
    link.click();
  };

  const handleEnvModeChange = (mode: EnvironmentMode) => {
    setEnvMode(mode);
    sceneRef.current?.setEnvironmentMode(mode);
  };

  const gridClass = [
    "workspace-grid",
    !showLeftDock ? "hide-left" : "",
    !showRightDock ? "hide-right" : "",
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="topbar-left">
          <button
            type="button"
            data-testid="btn-toggle-left-panel"
            className={`btn-secondary btn-icon ${showLeftDock ? "active" : ""}`}
            onClick={() => setShowLeftDock((v) => !v)}
            title="Ẩn/hiện bảng điều khiển trái"
          >
            <PanelLeft size={13} />
          </button>
          <span className="brand-mark">
            <Trees size={16} />
            Forest LiDAR GIS 3D
          </span>
          <span className="topbar-divider" />
          <span className="topbar-subtitle">
            Point Cloud · DTM/DSM/CHM · Botanical LOD0–LOD3 · AGB &amp; Carbon
          </span>
        </div>

        <div className="topbar-right">
          <div className="topbar-telemetry">
            {bundle ? (
              <span className="mono">
                {bundle.metadata.dataset_name} ·{" "}
                {bundle.metadata.point_count_clean.toLocaleString("en-US")} pts ·{" "}
                {bundle.metadata.processing_time_ms} ms
              </span>
            ) : (
              "Đang khởi tạo..."
            )}
          </div>
          <button
            type="button"
            data-testid="btn-toggle-right-panel"
            className={`btn-secondary btn-icon ${showRightDock ? "active" : ""}`}
            onClick={() => setShowRightDock((v) => !v)}
            title="Ẩn/hiện bảng phân tích phải"
          >
            <PanelRight size={13} />
          </button>
        </div>
      </header>

      <main className={gridClass}>
        {showLeftDock && (
          <ControlPanel
            datasets={datasets}
            params={params}
            loading={loading}
            onParamsChange={setParams}
            onRunProcess={(override) => runProcess(override ?? params)}
            onUploadFile={handleUploadFile}
            showPointCloud={showPointCloud}
            onTogglePointCloud={(v) => {
              setShowPointCloud(v);
              sceneRef.current?.setPointCloudVisible(v);
            }}
            pointColorMode={pointColorMode}
            onPointColorModeChange={(m) => {
              setPointColorMode(m);
              sceneRef.current?.setPointColorMode(m);
            }}
            pointSize={pointSize}
            onPointSizeChange={(s) => {
              setPointSize(s);
              sceneRef.current?.setPointSize(s);
            }}
            dtmMode={dtmMode}
            onDtmModeChange={(m) => {
              setDtmMode(m);
              sceneRef.current?.setDtmMode(m);
            }}
            dsmMode={dsmMode}
            onDsmModeChange={(m) => {
              setDsmMode(m);
              sceneRef.current?.setDsmMode(m);
            }}
            showTrees={showTrees}
            onToggleTrees={(v) => {
              setShowTrees(v);
              sceneRef.current?.setTreesVisible(v);
            }}
            lodMode={lodMode}
            onLodModeChange={(m) => {
              setLodMode(m);
              sceneRef.current?.setLodMode(m);
            }}
            onDistancePreset={(distM) => {
              setLodMode("auto");
              sceneRef.current?.setLodMode("auto");
              sceneRef.current?.setCameraDistancePreset(distM);
            }}
            sliceRatio={sliceRatio}
            onSliceRatioChange={(r) => {
              setSliceRatio(r);
              sceneRef.current?.setCrossSectionRatio(r);
            }}
          />
        )}

        <section className="viewport-center">
          <div ref={viewportHostRef} className="three-canvas-host" data-testid="three-viewport" />

          {bundle && (
            <LodTelemetryHud
              hud={hud}
              lodMode={lodMode}
              pointColorMode={pointColorMode}
              envMode={envMode}
              originUtm={bundle.metadata.origin_utm}
              onEnvModeChange={handleEnvModeChange}
              onResetCamera={() => sceneRef.current?.resetCamera()}
              onSnapshot={handleSnapshot}
            />
          )}

          {bundle && selectedTree && (
            <TreeInspectorCard
              tree={selectedTree}
              originUtm={bundle.metadata.origin_utm}
              onFocusTree={handleFocusTree}
              onClose={() => handleSelectTree(null)}
            />
          )}

          {loading && (
            <div data-testid="loading-overlay" className="loading-overlay">
              Đang xử lý dữ liệu LiDAR &amp; dựng mô hình 3D...
            </div>
          )}

          {errorMsg && (
            <div data-testid="error-banner" className="error-banner">
              {errorMsg}
            </div>
          )}
        </section>

        {showRightDock && (
          <aside className="sidebar-right">
            {bundle && (
              <>
                <Map2DPanel
                  bundle={bundle}
                  hud={hud}
                  selectedTree={selectedTree}
                  onFocusXY={(x, y) => sceneRef.current?.focusOnXY(x, y)}
                  onSelectTree={handleSelectTree}
                />
                <BiomassDashboard
                  bundle={bundle}
                  selectedTree={selectedTree}
                  onSelectTree={(t) => {
                    handleSelectTree(t);
                    handleFocusTree(t);
                  }}
                />
              </>
            )}
          </aside>
        )}
      </main>
    </div>
  );
};
