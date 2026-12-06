import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import type {
  EnvironmentMode,
  LodMode,
  PointColorMode,
  SceneBundleResponse,
  SurfaceDisplayMode,
  TelemetryHudState,
  TreeFeature,
} from "../types/gis3d";
import { PointCloudLayer } from "./PointCloudLayer";
import { SurfaceMeshLayer } from "./SurfaceMeshLayer";
import { TreeLodLayer } from "./TreeLodLayer";

export interface SceneViewerOptions {
  onTelemetry: (hud: TelemetryHudState) => void;
  onSelectTree: (tree: TreeFeature | null) => void;
}

function createAtmosphericSkyDome(): THREE.Mesh {
  const geom = new THREE.SphereGeometry(1450, 32, 20);
  const sunDir = new THREE.Vector3(110, -90, 160).normalize();
  const mat = new THREE.ShaderMaterial({
    side: THREE.BackSide,
    depthWrite: false,
    uniforms: {
      uSunDir: { value: sunDir },
      uZenith: { value: new THREE.Color(0x0f2944) },
      uMidSky: { value: new THREE.Color(0x28567a) },
      uHorizon: { value: new THREE.Color(0x4d7c99) },
      uNadir: { value: new THREE.Color(0x162636) },
      uSunGlow: { value: new THREE.Color(0xfef3c7) },
    },
    vertexShader: `
      varying vec3 vDir;
      void main() {
        vDir = normalize(position);
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: `
      uniform vec3 uSunDir;
      uniform vec3 uZenith;
      uniform vec3 uMidSky;
      uniform vec3 uHorizon;
      uniform vec3 uNadir;
      uniform vec3 uSunGlow;
      varying vec3 vDir;

      void main() {
        vec3 d = normalize(vDir);
        float z = d.z;
        vec3 col;
        if (z >= -0.22) {
          float tLow = smoothstep(-0.22, 0.24, z);
          float tHigh = smoothstep(0.18, 0.85, z);
          col = mix(uHorizon, uMidSky, tLow);
          col = mix(col, uZenith, tHigh);
        } else {
          col = mix(uHorizon, uNadir, smoothstep(-0.22, -0.58, z));
        }
        float sunAmt = max(dot(d, uSunDir), 0.0);
        col += uSunGlow * (0.16 * pow(sunAmt, 8.0) + 0.34 * pow(sunAmt, 48.0));
        gl_FragColor = vec4(col, 1.0);
      }
    `,
  });
  const sky = new THREE.Mesh(geom, mat);
  sky.name = "AtmosphericSkyDome";
  sky.frustumCulled = false;
  sky.renderOrder = -10;
  return sky;
}

export class ForestSceneManager {
  private readonly scene: THREE.Scene;
  private readonly camera: THREE.PerspectiveCamera;
  private readonly renderer: THREE.WebGLRenderer;
  private readonly controls: OrbitControls;
  private readonly clippingPlane: THREE.Plane;
  private readonly clippingPlanes: THREE.Plane[];
  private readonly skyDome: THREE.Mesh;

  private readonly pointCloudLayer: PointCloudLayer;
  private readonly surfaceLayer: SurfaceMeshLayer;
  private readonly treeLodLayer: TreeLodLayer;
  private readonly helpersGroup = new THREE.Group();

  private readonly raycaster = new THREE.Raycaster();
  private readonly pointerNdc = new THREE.Vector2();
  private pointerDownPos = { x: 0, y: 0 };

  private treeById = new Map<number, TreeFeature>();
  private boundsSpan = { xMin: -50, xMax: 50, yMin: -50, yMax: 50, zMid: 10 };
  private environmentMode: EnvironmentMode = "sky";
  private animFrameId = 0;
  private resizeObserver: ResizeObserver;
  private lastFpsTime = performance.now();
  private frameCounter = 0;
  private currentFps = 60;
  private lastHudEmit = 0;
  private hoverLocal: { x: number; y: number; z: number } | null = null;
  private disposed = false;
  private renderingPaused = false;

  constructor(
    private readonly container: HTMLElement,
    private readonly options: SceneViewerOptions
  ) {
    // Enforce unified GIS Z-up coordinate system before camera/controls creation
    THREE.Object3D.DEFAULT_UP.set(0, 0, 1);

    this.scene = new THREE.Scene();
    this.skyDome = createAtmosphericSkyDome();
    this.scene.add(this.skyDome);
    this.applyEnvironmentBackdrop("sky");

    const w = Math.max(1, container.clientWidth);
    const h = Math.max(1, container.clientHeight);
    this.camera = new THREE.PerspectiveCamera(48, w / h, 0.5, 2800);
    this.camera.up.set(0, 0, 1);
    this.camera.position.set(70, -85, 65);

    this.renderer = new THREE.WebGLRenderer({
      antialias: true,
      preserveDrawingBuffer: true,
      powerPreference: "high-performance",
    });
    const gl = this.renderer.getContext();
    const dbg = gl.getExtension("WEBGL_debug_renderer_info");
    const rendererName = dbg ? String(gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL) || "") : "";
    const isSoftwareWebGL = /swiftshader|llvmpipe|software/i.test(rendererName);

    this.renderer.setPixelRatio(isSoftwareWebGL ? 1 : Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.setSize(w, h);
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.06;
    this.renderer.localClippingEnabled = true;
    this.renderer.shadowMap.enabled = !isSoftwareWebGL;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    container.appendChild(this.renderer.domElement);

    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.enableDamping = true;
    this.controls.dampingFactor = 0.08;
    this.controls.maxPolarAngle = Math.PI * 0.85;
    this.controls.minDistance = 6;
    this.controls.maxDistance = 650;

    // Cross-section clipping plane along X axis
    this.clippingPlane = new THREE.Plane(new THREE.Vector3(-1, 0, 0), 10000);
    this.clippingPlanes = [this.clippingPlane];

    // Natural forestry illumination (sky-ground bounce + warm sunlight + cool fill)
    const hemi = new THREE.HemisphereLight(0xdbeafe, 0x292524, 0.95);
    this.scene.add(hemi);

    const sun = new THREE.DirectionalLight(0xfff7ed, 1.75);
    sun.position.set(110, -90, 160);
    sun.castShadow = !isSoftwareWebGL;
    sun.shadow.mapSize.set(1024, 1024);
    sun.shadow.camera.near = 10;
    sun.shadow.camera.far = 460;
    sun.shadow.bias = -0.0004;
    const d = 125;
    sun.shadow.camera.left = -d;
    sun.shadow.camera.right = d;
    sun.shadow.camera.top = d;
    sun.shadow.camera.bottom = -d;
    this.scene.add(sun);

    const fill = new THREE.DirectionalLight(0x93c5fd, 0.48);
    fill.position.set(-110, 105, 75);
    this.scene.add(fill);

    this.pointCloudLayer = new PointCloudLayer(this.clippingPlanes);
    this.surfaceLayer = new SurfaceMeshLayer(this.clippingPlanes);
    this.treeLodLayer = new TreeLodLayer(this.clippingPlanes);

    this.scene.add(this.helpersGroup);
    this.scene.add(this.surfaceLayer.group);
    this.scene.add(this.pointCloudLayer.group);
    this.scene.add(this.treeLodLayer.group);

    this.renderer.domElement.addEventListener("pointerdown", this.handlePointerDown);
    this.renderer.domElement.addEventListener("pointerup", this.handlePointerUp);
    this.renderer.domElement.addEventListener("pointermove", this.handlePointerMove);

    this.resizeObserver = new ResizeObserver(() => this.handleResize());
    this.resizeObserver.observe(container);

    this.animate();
  }

  private applyEnvironmentBackdrop(mode: EnvironmentMode): void {
    this.environmentMode = mode;
    if (mode === "sky") {
      this.skyDome.visible = true;
      this.scene.background = new THREE.Color(0x132436);
      this.scene.fog = new THREE.FogExp2(0x2b4558, 0.00072);
    } else {
      this.skyDome.visible = false;
      this.scene.background = new THREE.Color(0x0b1220);
      this.scene.fog = new THREE.FogExp2(0x0b1220, 0.0012);
    }
  }

  public setEnvironmentMode(mode: EnvironmentMode): void {
    this.applyEnvironmentBackdrop(mode);
    if (!this.disposed && !this.renderingPaused) {
      this.skyDome.position.copy(this.camera.position);
      this.renderer.render(this.scene, this.camera);
    }
  }

  public getEnvironmentMode(): EnvironmentMode {
    return this.environmentMode;
  }

  public loadBundle(
    bundle: SceneBundleResponse,
    opts: {
      pointColorMode: PointColorMode;
      pointSize: number;
      showPointCloud: boolean;
      dtmMode: SurfaceDisplayMode;
      dsmMode: SurfaceDisplayMode;
      showTrees: boolean;
      lodMode: LodMode;
      sliceRatio: number;
    }
  ): void {
    this.treeById.clear();
    for (const t of bundle.trees) {
      this.treeById.set(t.tree_id, t);
    }

    const b = bundle.metadata.bounds_local;
    this.boundsSpan = {
      xMin: b.x_min,
      xMax: b.x_max,
      yMin: b.y_min,
      yMax: b.y_max,
      zMid: 0.5 * (b.z_min + b.z_max),
    };

    this.pointCloudLayer.load(
      bundle.point_cloud,
      opts.pointColorMode,
      opts.pointSize,
      opts.showPointCloud
    );
    this.surfaceLayer.load(bundle.surfaces, opts.dtmMode, opts.dsmMode);
    this.rebuildHelpers(
      b.x_min,
      b.x_max,
      b.y_min,
      b.y_max,
      this.surfaceLayer.getPlinthBaseZ() - 0.12
    );
    this.treeLodLayer.load(bundle.trees, opts.lodMode, opts.showTrees);
    this.setCrossSectionRatio(opts.sliceRatio);
    this.resetCamera();
  }

  private rebuildHelpers(
    xMin: number,
    xMax: number,
    yMin: number,
    yMax: number,
    gridZ: number
  ): void {
    while (this.helpersGroup.children.length > 0) {
      const child = this.helpersGroup.children[0];
      this.helpersGroup.remove(child);
      if ((child as THREE.Line).geometry) (child as THREE.Line).geometry.dispose();
      if ((child as THREE.Line).material) {
        const mat = (child as THREE.Line).material;
        if (Array.isArray(mat)) mat.forEach((m) => m.dispose());
        else mat.dispose();
      }
    }

    const span = Math.max(xMax - xMin, yMax - yMin, 60);
    const gridSize = Math.ceil(span / 20) * 20 + 24;
    const grid = new THREE.GridHelper(
      gridSize,
      Math.max(10, Math.round(gridSize / 10)),
      0x283548,
      0x172030
    );
    grid.rotation.x = Math.PI / 2;
    grid.position.set(0.5 * (xMin + xMax), 0.5 * (yMin + yMax), gridZ);
    const gridMat = grid.material;
    if (Array.isArray(gridMat)) {
      gridMat.forEach((m) => {
        m.transparent = true;
        m.opacity = 0.45;
      });
    } else {
      gridMat.transparent = true;
      gridMat.opacity = 0.45;
    }
    this.helpersGroup.add(grid);
  }

  public resetCamera(): void {
    const { xMin, xMax, yMin, yMax, zMid } = this.boundsSpan;
    const cx = 0.5 * (xMin + xMax);
    const cy = 0.5 * (yMin + yMax);
    const span = Math.max(xMax - xMin, yMax - yMin, 50);
    this.controls.target.set(cx, cy, Math.max(4, zMid * 0.6));
    this.camera.position.set(cx + span * 0.68, cy - span * 0.78, span * 0.56);
    this.controls.update();
    this.emitTelemetryNow();
  }

  public setCameraDistancePreset(distanceM: number): void {
    const target = this.controls.target.clone();
    const dir = this.camera.position.clone().sub(target);
    if (dir.lengthSq() < 1e-4) {
      dir.set(0.6, -0.7, 0.45);
    }
    dir.normalize().multiplyScalar(distanceM);
    this.camera.position.copy(target).add(dir);
    this.controls.update();
    this.emitTelemetryNow();
  }

  public focusOnXY(x: number, y: number): void {
    const offset = this.camera.position.clone().sub(this.controls.target);
    this.controls.target.set(x, y, this.boundsSpan.zMid * 0.5);
    this.camera.position.copy(this.controls.target).add(offset);
    this.controls.update();
    this.emitTelemetryNow();
  }

  public setPointColorMode(mode: PointColorMode): void {
    this.pointCloudLayer.setColorMode(mode);
  }

  public setPointSize(size: number): void {
    this.pointCloudLayer.setPointSize(size);
  }

  public setPointCloudVisible(visible: boolean): void {
    this.pointCloudLayer.setVisible(visible);
    this.emitTelemetryNow();
  }

  public setDtmMode(mode: SurfaceDisplayMode): void {
    this.surfaceLayer.setDtmMode(mode);
    this.emitTelemetryNow();
  }

  public setDsmMode(mode: SurfaceDisplayMode): void {
    this.surfaceLayer.setDsmMode(mode);
    this.emitTelemetryNow();
  }

  public setTreesVisible(visible: boolean): void {
    this.treeLodLayer.setVisible(visible);
    this.emitTelemetryNow();
  }

  public setLodMode(mode: LodMode): void {
    this.treeLodLayer.applyLodMode(mode);
    this.emitTelemetryNow();
  }

  private emitTelemetryNow(): void {
    if (this.disposed) return;
    const lodStats = this.treeLodLayer.updateAndCollectStats(this.camera);
    const surfaceTris = this.surfaceLayer.getActiveTriangleCount();
    const dist = this.camera.position.distanceTo(this.controls.target);
    this.lastHudEmit = performance.now();
    this.options.onTelemetry({
      fps: this.currentFps,
      totalTriangles: lodStats.activeTriangles + surfaceTris,
      pointCountRendered: this.pointCloudLayer.getPointCount(),
      lodCounts: lodStats.lodCounts,
      cameraDistance: Number(dist.toFixed(1)),
      cameraX: Number(this.camera.position.x.toFixed(1)),
      cameraY: Number(this.camera.position.y.toFixed(1)),
      cameraTargetX: Number(this.controls.target.x.toFixed(1)),
      cameraTargetY: Number(this.controls.target.y.toFixed(1)),
      hoverLocal: this.hoverLocal,
    });
  }

  public setCrossSectionRatio(ratio: number): void {
    if (ratio >= 0.999) {
      this.clippingPlane.constant = 10000;
      return;
    }
    const { xMin, xMax } = this.boundsSpan;
    const xCut = xMin + ratio * (xMax - xMin);
    this.clippingPlane.constant = xCut;
  }

  public selectTree(tree: TreeFeature | null): void {
    this.treeLodLayer.highlightTree(tree);
  }

  public captureSnapshotDataUrl(): string {
    this.renderer.render(this.scene, this.camera);
    return this.renderer.domElement.toDataURL("image/png");
  }

  public setRenderingPaused(paused: boolean): void {
    this.renderingPaused = paused;
  }

  public getTreeScreenPoint(treeId: number): { x: number; y: number } | null {
    const t = this.treeById.get(treeId);
    if (!t) return null;
    const worldPt = new THREE.Vector3(t.x, t.y, t.z_base + t.height_m * 0.6);
    if (!this.isPointVisibleByClip(worldPt)) return null;
    const ndc = worldPt.clone().project(this.camera);
    if (ndc.z < -1 || ndc.z > 1) return null;
    const rect = this.renderer.domElement.getBoundingClientRect();
    return {
      x: rect.left + ((ndc.x + 1) * 0.5) * rect.width,
      y: rect.top + ((-ndc.y + 1) * 0.5) * rect.height,
    };
  }

  public getCanvasRect(): DOMRect {
    return this.renderer.domElement.getBoundingClientRect();
  }

  private isPointVisibleByClip(p: THREE.Vector3): boolean {
    return this.clippingPlane.distanceToPoint(p) >= -1e-4;
  }

  private handleResize(): void {
    if (this.disposed) return;
    const w = Math.max(1, this.container.clientWidth);
    const h = Math.max(1, this.container.clientHeight);
    this.camera.aspect = w / h;
    this.camera.updateProjectionMatrix();
    this.renderer.setSize(w, h);
  }

  private updatePointerNdc(e: PointerEvent): void {
    const rect = this.renderer.domElement.getBoundingClientRect();
    this.pointerNdc.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
    this.pointerNdc.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
  }

  private handlePointerDown = (e: PointerEvent): void => {
    this.pointerDownPos = { x: e.clientX, y: e.clientY };
  };

  private handlePointerMove = (e: PointerEvent): void => {
    this.updatePointerNdc(e);
    this.raycaster.setFromCamera(this.pointerNdc, this.camera);
    const hits = this.raycaster
      .intersectObjects(
        [this.surfaceLayer.group, ...this.treeLodLayer.getPickableObjects()],
        true
      )
      .filter((h) => this.isPointVisibleByClip(h.point));
    if (hits.length > 0) {
      const p = hits[0].point;
      this.hoverLocal = {
        x: Number(p.x.toFixed(2)),
        y: Number(p.y.toFixed(2)),
        z: Number(p.z.toFixed(2)),
      };
    } else {
      this.hoverLocal = null;
    }
  };

  private handlePointerUp = (e: PointerEvent): void => {
    const dx = e.clientX - this.pointerDownPos.x;
    const dy = e.clientY - this.pointerDownPos.y;
    if (dx * dx + dy * dy > 25) return;

    this.updatePointerNdc(e);
    this.raycaster.setFromCamera(this.pointerNdc, this.camera);
    const pickTargets = this.treeLodLayer.getPickableObjects();
    if (pickTargets.length === 0) return;

    const hits = this.raycaster
      .intersectObjects(pickTargets, true)
      .filter((h) => this.isPointVisibleByClip(h.point));
    if (hits.length > 0) {
      let obj: THREE.Object3D | null = hits[0].object;
      while (obj && obj.userData.treeId === undefined) {
        obj = obj.parent;
      }
      const treeId = obj?.userData?.treeId as number | undefined;
      if (treeId !== undefined) {
        const tree = this.treeById.get(treeId) ?? null;
        this.treeLodLayer.highlightTree(tree);
        this.options.onSelectTree(tree);
        return;
      }
    }
    this.treeLodLayer.highlightTree(null);
    this.options.onSelectTree(null);
  };

  private animate = (): void => {
    if (this.disposed) return;
    this.animFrameId = requestAnimationFrame(this.animate);
    if (this.renderingPaused) return;
    this.controls.update();
    this.skyDome.position.copy(this.camera.position);

    const lodStats = this.treeLodLayer.updateAndCollectStats(this.camera);
    const surfaceTris = this.surfaceLayer.getActiveTriangleCount();

    this.renderer.render(this.scene, this.camera);

    const now = performance.now();
    this.frameCounter++;
    if (now - this.lastFpsTime >= 500) {
      this.currentFps = Math.round((this.frameCounter * 1000) / (now - this.lastFpsTime));
      this.frameCounter = 0;
      this.lastFpsTime = now;
    }

    if (now - this.lastHudEmit >= 160) {
      this.lastHudEmit = now;
      const dist = this.camera.position.distanceTo(this.controls.target);
      this.options.onTelemetry({
        fps: this.currentFps,
        totalTriangles: lodStats.activeTriangles + surfaceTris,
        pointCountRendered: this.pointCloudLayer.getPointCount(),
        lodCounts: lodStats.lodCounts,
        cameraDistance: Number(dist.toFixed(1)),
        cameraX: Number(this.camera.position.x.toFixed(1)),
        cameraY: Number(this.camera.position.y.toFixed(1)),
        cameraTargetX: Number(this.controls.target.x.toFixed(1)),
        cameraTargetY: Number(this.controls.target.y.toFixed(1)),
        hoverLocal: this.hoverLocal,
      });
    }
  };

  public dispose(): void {
    this.disposed = true;
    cancelAnimationFrame(this.animFrameId);
    this.resizeObserver.disconnect();
    this.renderer.domElement.removeEventListener("pointerdown", this.handlePointerDown);
    this.renderer.domElement.removeEventListener("pointerup", this.handlePointerUp);
    this.renderer.domElement.removeEventListener("pointermove", this.handlePointerMove);
    this.skyDome.geometry.dispose();
    (this.skyDome.material as THREE.Material).dispose();
    this.pointCloudLayer.destroy();
    this.surfaceLayer.dispose();
    this.treeLodLayer.destroy();
    this.controls.dispose();
    this.renderer.dispose();
    if (this.renderer.domElement.parentElement === this.container) {
      this.container.removeChild(this.renderer.domElement);
    }
  }
}
