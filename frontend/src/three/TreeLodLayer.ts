import * as THREE from "three";
import type { BiomeMode, LodMode, TreeFeature } from "../types/gis3d";
import { CHM_STOPS, sampleStopRamp } from "../utils/colorRamps";
import { ProceduralTreePool } from "./ProceduralTreePool";

interface TreeLodEntry {
  tree: TreeFeature;
  lod: THREE.LOD;
  levelGroups: [THREE.Group, THREE.Group, THREE.Group, THREE.Group];
  levelTris: [number, number, number, number];
}

function geometryTriCount(geom: THREE.BufferGeometry): number {
  if (geom.index) {
    return Math.round(geom.index.count / 3);
  }
  const pos = geom.getAttribute("position");
  return pos ? Math.round(pos.count / 3) : 0;
}

function buildShapeFromPolygon(
  polygon: Array<[number, number]>,
  cx: number,
  cy: number
): THREE.Shape {
  const shape = new THREE.Shape();
  if (polygon.length < 3) {
    shape.absarc(0, 0, 1.0, 0, Math.PI * 2, false);
    return shape;
  }
  shape.moveTo(polygon[0][0] - cx, polygon[0][1] - cy);
  for (let i = 1; i < polygon.length; i++) {
    shape.lineTo(polygon[i][0] - cx, polygon[i][1] - cy);
  }
  shape.closePath();
  return shape;
}

function applyVerticalPrismColors(
  geom: THREE.BufferGeometry,
  heightM: number,
  topRgb: [number, number, number]
): void {
  const pos = geom.getAttribute("position") as THREE.BufferAttribute;
  const colors = new Float32Array(pos.count * 3);
  const invH = 1 / Math.max(1, heightM);
  for (let i = 0; i < pos.count; i++) {
    const zFrac = Math.max(0, Math.min(1, pos.getZ(i) * invH));
    const shade = 0.42 + 0.58 * zFrac;
    colors[i * 3] = topRgb[0] * shade;
    colors[i * 3 + 1] = topRgb[1] * shade;
    colors[i * 3 + 2] = topRgb[2] * shade;
  }
  geom.setAttribute("color", new THREE.BufferAttribute(colors, 3));
}

export class TreeLodLayer {
  public readonly group = new THREE.Group();
  private readonly treePool: ProceduralTreePool;
  private entries: TreeLodEntry[] = [];
  private geometriesToDispose: THREE.BufferGeometry[] = [];
  private materialsToDispose: THREE.Material[] = [];
  private selectionBeacon: THREE.Group | null = null;
  private lodMode: LodMode = "auto";
  private visible = true;

  // LOD distance thresholds (in meters)
  private readonly distLod2 = 66;
  private readonly distLod1 = 168;
  private readonly distLod0 = 205;

  constructor(private clippingPlanes: THREE.Plane[]) {
    this.group.name = "TreeLodLayer";
    this.treePool = new ProceduralTreePool(clippingPlanes);
  }

  public load(trees: TreeFeature[], lodMode: LodMode, visible: boolean): void {
    this.dispose();
    this.lodMode = lodMode;
    this.visible = visible;
    this.group.visible = visible;

    if (trees.length === 0) return;

    const biome: BiomeMode =
      trees[0].lod.lod2_params.crown_shape === "cone" ? "conifer" : "tropical";
    const pool = this.treePool.getBiomePool(biome);

    let maxH = 10;
    for (const t of trees) {
      if (t.height_m > maxH) maxH = t.height_m;
    }

    // Shared palette for cartographic LOD0 & invisible biometric raycast proxy
    const paletteCount = 8;
    const lod0FillMats: THREE.MeshBasicMaterial[] = [];

    for (let b = 0; b < paletteCount; b++) {
      const frac = b / (paletteCount - 1);
      const rgb = sampleStopRamp(CHM_STOPS, 0.22 + 0.72 * frac);
      const color = new THREE.Color(rgb[0], rgb[1], rgb[2]);

      const m0 = new THREE.MeshBasicMaterial({
        color,
        transparent: true,
        opacity: 0.46,
        side: THREE.DoubleSide,
        clippingPlanes: this.clippingPlanes,
      });
      lod0FillMats.push(m0);
      this.materialsToDispose.push(m0);
    }

    const pickProxyMat = new THREE.MeshBasicMaterial({
      transparent: true,
      opacity: 0,
      depthWrite: false,
      colorWrite: false,
      clippingPlanes: this.clippingPlanes,
    });
    this.materialsToDispose.push(pickProxyMat);

    const lod1PrismMat = new THREE.MeshStandardMaterial({
      vertexColors: true,
      roughness: 0.76,
      metalness: 0.03,
      transparent: true,
      opacity: 0.9,
      clippingPlanes: this.clippingPlanes,
    });
    const lod0RingMat = new THREE.LineBasicMaterial({
      color: 0x6ee7b7,
      transparent: true,
      opacity: 0.85,
      clippingPlanes: this.clippingPlanes,
    });
    const lod1CapLineMat = new THREE.LineBasicMaterial({
      color: 0xa7f3d0,
      transparent: true,
      opacity: 0.45,
      clippingPlanes: this.clippingPlanes,
    });
    this.materialsToDispose.push(lod1PrismMat, lod0RingMat, lod1CapLineMat);

    // Shared volumetric pick/shadow core for LOD2
    const sharedLod2CoreGeom = new THREE.IcosahedronGeometry(1.0, 1);
    const lod2CoreTris = geometryTriCount(sharedLod2CoreGeom);
    this.geometriesToDispose.push(sharedLod2CoreGeom);

    for (const tree of trees) {
      const hNorm = Math.min(1, Math.max(0, tree.height_m / maxH));
      const bucket = Math.min(paletteCount - 1, Math.floor(hNorm * paletteCount));
      const topRgb: [number, number, number] = [
        0.10 + 0.15 * hNorm,
        0.32 + 0.28 * hNorm,
        0.19 + 0.14 * hNorm,
      ];

      const lod = new THREE.LOD();
      lod.position.set(tree.x, tree.y, tree.z_base);
      lod.userData.treeId = tree.tree_id;

      const shape = buildShapeFromPolygon(tree.lod.lod0_polygon, tree.x, tree.y);

      // --- LOD0: 2.5D Cartographic Crown Footprint + Perimeter ---
      const lod0Group = new THREE.Group();
      const shapeGeom = new THREE.ShapeGeometry(shape);
      const lod0Mesh = new THREE.Mesh(shapeGeom, lod0FillMats[bucket]);
      lod0Mesh.position.z = 0.14;
      lod0Mesh.userData.treeId = tree.tree_id;
      lod0Group.add(lod0Mesh);

      const outlinePts = shape.getPoints().map((p) => new THREE.Vector3(p.x, p.y, 0.2));
      const outlineGeom = new THREE.BufferGeometry().setFromPoints(outlinePts);
      lod0Group.add(new THREE.LineLoop(outlineGeom, lod0RingMat));
      this.geometriesToDispose.push(shapeGeom, outlineGeom);
      const tri0 = Math.max(1, geometryTriCount(shapeGeom));

      // --- LOD1: Height-Shaded Extruded GIS Allometric Prism ---
      const lod1Group = new THREE.Group();
      const depth = Math.max(1.0, tree.height_m);
      const extrudeGeom = new THREE.ExtrudeGeometry(shape, {
        depth,
        bevelEnabled: false,
        steps: 1,
      });
      applyVerticalPrismColors(extrudeGeom, depth, topRgb);
      const lod1Mesh = new THREE.Mesh(extrudeGeom, lod1PrismMat);
      lod1Mesh.castShadow = true;
      lod1Mesh.receiveShadow = true;
      lod1Mesh.userData.treeId = tree.tree_id;
      lod1Group.add(lod1Mesh);

      const capPts = shape.getPoints().map((p) => new THREE.Vector3(p.x, p.y, depth + 0.03));
      const capGeom = new THREE.BufferGeometry().setFromPoints(capPts);
      lod1Group.add(new THREE.LineLoop(capGeom, lod1CapLineMat));
      this.geometriesToDispose.push(extrudeGeom, capGeom);
      const tri1 = Math.max(tri0 + 4, geometryTriCount(extrudeGeom));

      // Botanical parameters shared by LOD2 & LOD3 (@dgreenheck/ez-tree)
      const variantIdx = tree.tree_id % pool.lod2Variants.length;
      const leafMat = pool.leafMats[(tree.tree_id + bucket) % pool.leafMats.length];
      const azimuthRad = (tree.tree_id * 2.3999632) % (Math.PI * 2);
      const crownScaleXY = Math.max(
        0.95,
        (biome === "conifer" ? 0.56 : 0.58) * tree.crown_diameter_m
      );
      const crownH = Math.max(1.0, tree.height_m - tree.crown_base_m);

      // --- LOD2: Mid-Poly Botanical ez-tree + Interior Canopy Core ---
      const lod2Group = new THREE.Group();
      const v2 = pool.lod2Variants[variantIdx];
      const bot2 = new THREE.Group();
      bot2.rotation.z = azimuthRad;
      bot2.scale.set(crownScaleXY, crownScaleXY, tree.height_m);

      const branches2 = new THREE.Mesh(v2.branchesGeom, pool.barkMat);
      branches2.castShadow = true;
      branches2.receiveShadow = true;
      branches2.userData.treeId = tree.tree_id;
      const leaves2 = new THREE.Mesh(v2.leavesGeom, leafMat);
      leaves2.castShadow = true;
      leaves2.receiveShadow = true;
      leaves2.userData.treeId = tree.tree_id;
      bot2.add(branches2, leaves2);
      lod2Group.add(bot2);

      const core2 = new THREE.Mesh(sharedLod2CoreGeom, pickProxyMat);
      const coreR = Math.max(0.65, 0.34 * tree.crown_diameter_m);
      core2.scale.set(coreR, coreR, crownH * 0.44);
      core2.position.z = tree.crown_base_m + crownH * 0.52;
      core2.userData.treeId = tree.tree_id;
      lod2Group.add(core2);
      const tri2 = Math.max(tri1 + 24, v2.totalTris + lod2CoreTris);

      // --- LOD3: High-Detail Botanical ez-tree + LiDAR 3D Biometric Crown Hull ---
      const lod3Group = new THREE.Group();
      const v3 = pool.lod3Variants[variantIdx];
      const bot3 = new THREE.Group();
      bot3.rotation.z = azimuthRad;
      bot3.scale.set(crownScaleXY, crownScaleXY, tree.height_m);

      const branches3 = new THREE.Mesh(v3.branchesGeom, pool.barkMat);
      branches3.castShadow = true;
      branches3.receiveShadow = true;
      branches3.userData.treeId = tree.tree_id;
      const leaves3 = new THREE.Mesh(v3.leavesGeom, leafMat);
      leaves3.castShadow = true;
      leaves3.receiveShadow = true;
      leaves3.userData.treeId = tree.tree_id;
      bot3.add(branches3, leaves3);
      lod3Group.add(bot3);

      const hullGeom = new THREE.BufferGeometry();
      hullGeom.setAttribute(
        "position",
        new THREE.Float32BufferAttribute(tree.lod.lod3_mesh.vertices, 3)
      );
      hullGeom.setIndex(tree.lod.lod3_mesh.faces);
      hullGeom.computeVertexNormals();
      hullGeom.computeBoundingSphere();
      const hullMesh = new THREE.Mesh(hullGeom, pickProxyMat);
      hullMesh.userData.treeId = tree.tree_id;
      lod3Group.add(hullMesh);
      this.geometriesToDispose.push(hullGeom);
      const tri3 = Math.max(tri2 + 64, v3.totalTris + geometryTriCount(hullGeom));

      lod.addLevel(lod3Group, 0);
      lod.addLevel(lod2Group, this.distLod2);
      lod.addLevel(lod1Group, this.distLod1);
      lod.addLevel(lod0Group, this.distLod0);

      this.group.add(lod);
      this.entries.push({
        tree,
        lod,
        levelGroups: [lod0Group, lod1Group, lod2Group, lod3Group],
        levelTris: [tri0, tri1, tri2, tri3],
      });
    }

    this.applyLodMode(lodMode);
  }

  public applyLodMode(mode: LodMode): void {
    this.lodMode = mode;
    for (const entry of this.entries) {
      if (mode === "auto") {
        entry.lod.autoUpdate = true;
      } else {
        entry.lod.autoUpdate = false;
        for (let lvl = 0; lvl < 4; lvl++) {
          entry.levelGroups[lvl].visible = lvl === mode;
        }
      }
    }
  }

  public setVisible(visible: boolean): void {
    this.visible = visible;
    this.group.visible = visible;
  }

  public updateAndCollectStats(camera: THREE.Camera): {
    lodCounts: [number, number, number, number];
    activeTriangles: number;
  } {
    const lodCounts: [number, number, number, number] = [0, 0, 0, 0];
    let activeTriangles = 0;
    if (!this.visible) {
      return { lodCounts, activeTriangles };
    }

    for (const entry of this.entries) {
      if (this.lodMode === "auto") {
        entry.lod.update(camera);
        const levelIdx = entry.lod.getCurrentLevel();
        const actualLod = 3 - Math.min(3, Math.max(0, levelIdx));
        lodCounts[actualLod]++;
        activeTriangles += entry.levelTris[actualLod];
      } else {
        lodCounts[this.lodMode]++;
        activeTriangles += entry.levelTris[this.lodMode];
      }
    }
    return { lodCounts, activeTriangles };
  }

  public highlightTree(tree: TreeFeature | null): void {
    if (this.selectionBeacon) {
      this.selectionBeacon.traverse((obj) => {
        if ((obj as THREE.Mesh).geometry) (obj as THREE.Mesh).geometry.dispose();
        if ((obj as THREE.Mesh).material) {
          const mat = (obj as THREE.Mesh).material;
          if (Array.isArray(mat)) mat.forEach((m) => m.dispose());
          else mat.dispose();
        }
      });
      this.group.remove(this.selectionBeacon);
      this.selectionBeacon = null;
    }

    if (!tree) return;

    const beacon = new THREE.Group();
    beacon.position.set(tree.x, tree.y, tree.z_base);

    const ringRadius = Math.max(1.2, 0.54 * tree.crown_diameter_m);
    const ringGeom = new THREE.RingGeometry(ringRadius * 0.92, ringRadius * 1.04, 40);
    const ringMat = new THREE.MeshBasicMaterial({
      color: 0x2dd4bf,
      side: THREE.DoubleSide,
      transparent: true,
      opacity: 0.92,
    });
    const ringMesh = new THREE.Mesh(ringGeom, ringMat);
    ringMesh.position.z = 0.22;
    beacon.add(ringMesh);

    // 4 cardinal survey ticks + vertical plumb line
    const tickVerts: number[] = [0, 0, 0, 0, 0, tree.height_m + 2.2];
    for (const ang of [0, Math.PI / 2, Math.PI, (3 * Math.PI) / 2]) {
      const c = Math.cos(ang);
      const s = Math.sin(ang);
      tickVerts.push(
        c * ringRadius * 1.06,
        s * ringRadius * 1.06,
        0.24,
        c * ringRadius * 1.32,
        s * ringRadius * 1.32,
        0.24
      );
    }
    const tickGeom = new THREE.BufferGeometry();
    tickGeom.setAttribute("position", new THREE.Float32BufferAttribute(tickVerts, 3));
    const tickMat = new THREE.LineBasicMaterial({
      color: 0x2dd4bf,
      transparent: true,
      opacity: 0.9,
    });
    beacon.add(new THREE.LineSegments(tickGeom, tickMat));

    // Subtle upper crown caliper ring
    const caliperPts: THREE.Vector3[] = [];
    const segs = 36;
    const zCaliper = tree.crown_base_m + 0.55 * (tree.height_m - tree.crown_base_m);
    for (let i = 0; i < segs; i++) {
      const a = (i / segs) * Math.PI * 2;
      caliperPts.push(
        new THREE.Vector3(Math.cos(a) * ringRadius, Math.sin(a) * ringRadius, zCaliper)
      );
    }
    const caliperGeom = new THREE.BufferGeometry().setFromPoints(caliperPts);
    const caliperMat = new THREE.LineLoop(
      caliperGeom,
      new THREE.LineBasicMaterial({
        color: 0x38bdf8,
        transparent: true,
        opacity: 0.72,
      })
    );
    beacon.add(caliperMat);

    this.selectionBeacon = beacon;
    this.group.add(beacon);
  }

  public getPickableObjects(): THREE.Object3D[] {
    return this.visible ? [this.group] : [];
  }

  public dispose(): void {
    this.highlightTree(null);
    for (const entry of this.entries) {
      this.group.remove(entry.lod);
    }
    this.entries = [];
    for (const g of this.geometriesToDispose) {
      g.dispose();
    }
    this.geometriesToDispose = [];
    for (const m of this.materialsToDispose) {
      m.dispose();
    }
    this.materialsToDispose = [];
  }

  public destroy(): void {
    this.dispose();
    this.treePool.destroy();
  }
}
