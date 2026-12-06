import * as THREE from "three";
import type { SurfaceDisplayMode, SurfacesData } from "../types/gis3d";
import {
  CHM_STOPS,
  TERRAIN_HYPSOMETRIC_STOPS,
  sampleStopRamp,
  type RgbTuple,
} from "../utils/colorRamps";

interface GridBuildResult {
  geom: THREE.BufferGeometry;
  triCount: number;
  xs: number[];
  ys: number[];
}

function buildGridGeometry(
  surfaces: SurfacesData,
  zValues: number[],
  colorRampFn?: (ix: number, iy: number, idx: number, nz: number) => RgbTuple
): GridBuildResult {
  const { nx, ny, grid_res, x_min, y_min } = surfaces;
  const stride = Math.max(1, Math.ceil(Math.sqrt((nx * ny) / 40_000)));
  const xs: number[] = [];
  const ys: number[] = [];
  for (let ix = 0; ix < nx; ix += stride) xs.push(ix);
  if (xs[xs.length - 1] !== nx - 1) xs.push(nx - 1);
  for (let iy = 0; iy < ny; iy += stride) ys.push(iy);
  if (ys[ys.length - 1] !== ny - 1) ys.push(ny - 1);

  const snx = xs.length;
  const sny = ys.length;
  const vertexCount = snx * sny;
  const positions = new Float32Array(vertexCount * 3);

  for (let sy = 0; sy < sny; sy++) {
    const iy = ys[sy];
    const y = y_min + iy * grid_res;
    for (let sx = 0; sx < snx; sx++) {
      const ix = xs[sx];
      const idx = iy * nx + ix;
      const x = x_min + ix * grid_res;
      const z = zValues[idx];
      const o = (sy * snx + sx) * 3;
      positions[o] = x;
      positions[o + 1] = y;
      positions[o + 2] = z;
    }
  }

  const quadCount = (snx - 1) * (sny - 1);
  const indices = new Uint32Array(quadCount * 6);
  let ptr = 0;
  for (let sy = 0; sy < sny - 1; sy++) {
    for (let sx = 0; sx < snx - 1; sx++) {
      const i00 = sy * snx + sx;
      const i10 = i00 + 1;
      const i01 = i00 + snx;
      const i11 = i01 + 1;
      indices[ptr++] = i00;
      indices[ptr++] = i10;
      indices[ptr++] = i11;
      indices[ptr++] = i00;
      indices[ptr++] = i11;
      indices[ptr++] = i01;
    }
  }

  const geom = new THREE.BufferGeometry();
  geom.setAttribute("position", new THREE.BufferAttribute(positions, 3));
  geom.setIndex(new THREE.BufferAttribute(indices, 1));
  geom.computeVertexNormals();

  const colors = new Float32Array(vertexCount * 3);
  const normalAttr = geom.getAttribute("normal") as THREE.BufferAttribute;
  for (let sy = 0; sy < sny; sy++) {
    const iy = ys[sy];
    for (let sx = 0; sx < snx; sx++) {
      const ix = xs[sx];
      const idx = iy * nx + ix;
      const vIdx = sy * snx + sx;
      const nz = Math.abs(normalAttr.getZ(vIdx));
      const rgb = colorRampFn ? colorRampFn(ix, iy, idx, nz) : ([0.3, 0.3, 0.3] as RgbTuple);
      const o = vIdx * 3;
      colors[o] = rgb[0];
      colors[o + 1] = rgb[1];
      colors[o + 2] = rgb[2];
    }
  }
  geom.setAttribute("color", new THREE.BufferAttribute(colors, 3));
  geom.computeBoundingSphere();

  return { geom, triCount: quadCount * 2, xs, ys };
}

function buildGeologicalPlinth(
  surfaces: SurfacesData,
  xs: number[],
  ys: number[],
  zBase: number
): { geom: THREE.BufferGeometry; triCount: number } {
  const { nx, grid_res, x_min, y_min, dtm } = surfaces;
  const snx = xs.length;
  const sny = ys.length;

  // Collect ordered outer perimeter samples (x, y, zTop) counter-clockwise
  const ring: Array<[number, number, number]> = [];
  // South edge (sy = 0, sx: 0 -> snx - 1)
  for (let sx = 0; sx < snx; sx++) {
    const ix = xs[sx];
    const iy = ys[0];
    ring.push([x_min + ix * grid_res, y_min + iy * grid_res, dtm[iy * nx + ix]]);
  }
  // East edge (sx = snx - 1, sy: 1 -> sny - 1)
  for (let sy = 1; sy < sny; sy++) {
    const ix = xs[snx - 1];
    const iy = ys[sy];
    ring.push([x_min + ix * grid_res, y_min + iy * grid_res, dtm[iy * nx + ix]]);
  }
  // North edge (sy = sny - 1, sx: snx - 2 -> 0)
  for (let sx = snx - 2; sx >= 0; sx--) {
    const ix = xs[sx];
    const iy = ys[sny - 1];
    ring.push([x_min + ix * grid_res, y_min + iy * grid_res, dtm[iy * nx + ix]]);
  }
  // West edge (sx = 0, sy: sny - 2 -> 1)
  for (let sy = sny - 2; sy >= 1; sy--) {
    const ix = xs[0];
    const iy = ys[sy];
    ring.push([x_min + ix * grid_res, y_min + iy * grid_res, dtm[iy * nx + ix]]);
  }

  const pos: number[] = [];
  const col: number[] = [];
  const topSoil: RgbTuple = [0.22, 0.19, 0.14];
  const midLoam: RgbTuple = [0.30, 0.23, 0.17];
  const deepSlate: RgbTuple = [0.14, 0.16, 0.20];

  const pushTri = (
    a: [number, number, number],
    ca: RgbTuple,
    b: [number, number, number],
    cb: RgbTuple,
    c: [number, number, number],
    cc: RgbTuple
  ) => {
    pos.push(a[0], a[1], a[2], b[0], b[1], b[2], c[0], c[1], c[2]);
    col.push(ca[0], ca[1], ca[2], cb[0], cb[1], cb[2], cc[0], cc[1], cc[2]);
  };

  for (let i = 0; i < ring.length; i++) {
    const [ax, ay, az] = ring[i];
    const [bx, by, bz] = ring[(i + 1) % ring.length];
    const aMid = zBase + 0.58 * (az - zBase);
    const bMid = zBase + 0.58 * (bz - zBase);

    // Upper soil horizon quad
    pushTri([ax, ay, az], topSoil, [ax, ay, aMid], midLoam, [bx, by, bMid], midLoam);
    pushTri([ax, ay, az], topSoil, [bx, by, bMid], midLoam, [bx, by, bz], topSoil);

    // Lower bedrock strata quad
    pushTri([ax, ay, aMid], midLoam, [ax, ay, zBase], deepSlate, [bx, by, zBase], deepSlate);
    pushTri([ax, ay, aMid], midLoam, [bx, by, zBase], deepSlate, [bx, by, bMid], midLoam);
  }

  // Bottom base plate
  const xMax = x_min + xs[snx - 1] * grid_res;
  const yMax = y_min + ys[sny - 1] * grid_res;
  const baseCol: RgbTuple = [0.10, 0.12, 0.16];
  pushTri([x_min, y_min, zBase], baseCol, [x_min, yMax, zBase], baseCol, [xMax, yMax, zBase], baseCol);
  pushTri([x_min, y_min, zBase], baseCol, [xMax, yMax, zBase], baseCol, [xMax, y_min, zBase], baseCol);

  const geom = new THREE.BufferGeometry();
  geom.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  geom.setAttribute("color", new THREE.Float32BufferAttribute(col, 3));
  geom.computeVertexNormals();
  geom.computeBoundingSphere();

  return { geom, triCount: Math.round(pos.length / 9) };
}

function buildContourSet(
  surfaces: SurfacesData,
  intervalM: number,
  skipMultipleOf: number | null,
  colorHex: number,
  opacity: number,
  clippingPlanes: THREE.Plane[]
): THREE.LineSegments | null {
  const { nx, ny, grid_res, x_min, y_min, dtm } = surfaces;
  let zMin = Infinity;
  let zMax = -Infinity;
  for (let i = 0; i < dtm.length; i++) {
    if (dtm[i] < zMin) zMin = dtm[i];
    if (dtm[i] > zMax) zMax = dtm[i];
  }
  if (zMax - zMin < intervalM * 0.5) return null;

  const segVerts: number[] = [];
  const startStep = Math.ceil(zMin / intervalM);
  const endStep = Math.floor(zMax / intervalM);

  for (let step = startStep; step <= endStep; step++) {
    const level = step * intervalM;
    if (
      skipMultipleOf !== null &&
      Math.abs(level - Math.round(level / skipMultipleOf) * skipMultipleOf) < 1e-4
    ) {
      continue;
    }

    for (let iy = 0; iy < ny - 1; iy++) {
      const y0 = y_min + iy * grid_res;
      const y1 = y0 + grid_res;
      for (let ix = 0; ix < nx - 1; ix++) {
        const x0 = x_min + ix * grid_res;
        const x1 = x0 + grid_res;
        const v00 = dtm[iy * nx + ix];
        const v10 = dtm[iy * nx + ix + 1];
        const v11 = dtm[(iy + 1) * nx + ix + 1];
        const v01 = dtm[(iy + 1) * nx + ix];

        const pts: Array<[number, number]> = [];
        const interp = (
          va: number,
          vb: number,
          ax: number,
          ay: number,
          bx: number,
          by: number
        ) => {
          if ((va < level && vb >= level) || (vb < level && va >= level)) {
            const t = (level - va) / (vb - va);
            pts.push([ax + t * (bx - ax), ay + t * (by - ay)]);
          }
        };

        interp(v00, v10, x0, y0, x1, y0);
        interp(v10, v11, x1, y0, x1, y1);
        interp(v11, v01, x1, y1, x0, y1);
        interp(v01, v00, x0, y1, x0, y0);

        if (pts.length >= 2) {
          segVerts.push(pts[0][0], pts[0][1], level + 0.05);
          segVerts.push(pts[1][0], pts[1][1], level + 0.05);
        }
      }
    }
  }

  if (segVerts.length === 0) return null;
  const geom = new THREE.BufferGeometry();
  geom.setAttribute("position", new THREE.Float32BufferAttribute(segVerts, 3));
  const mat = new THREE.LineBasicMaterial({
    color: colorHex,
    transparent: true,
    opacity,
    clippingPlanes,
  });
  return new THREE.LineSegments(geom, mat);
}

export class SurfaceMeshLayer {
  public readonly group = new THREE.Group();
  private dtmMesh: THREE.Mesh | null = null;
  private dtmMat: THREE.MeshStandardMaterial | null = null;
  private plinthMesh: THREE.Mesh | null = null;
  private plinthMat: THREE.MeshStandardMaterial | null = null;
  private dtmMinorContours: THREE.LineSegments | null = null;
  private dtmMajorContours: THREE.LineSegments | null = null;

  private dsmMesh: THREE.Mesh | null = null;
  private dsmMat: THREE.MeshStandardMaterial | null = null;

  private gridTriCount = 0;
  private plinthTriCount = 0;
  private plinthBaseZ = -6.0;

  constructor(private clippingPlanes: THREE.Plane[]) {
    this.group.name = "SurfaceMeshLayer";
  }

  public load(
    surfaces: SurfacesData,
    dtmMode: SurfaceDisplayMode,
    dsmMode: SurfaceDisplayMode
  ): void {
    this.dispose();
    const { dtm, dsm, chm } = surfaces;

    let dtmMin = Infinity;
    let dtmMax = -Infinity;
    let chmMax = 1.0;
    for (let i = 0; i < dtm.length; i++) {
      if (dtm[i] < dtmMin) dtmMin = dtm[i];
      if (dtm[i] > dtmMax) dtmMax = dtm[i];
      if (chm[i] > chmMax) chmMax = chm[i];
    }
    const dtmSpan = Math.max(1.0, dtmMax - dtmMin);
    this.plinthBaseZ = dtmMin - Math.max(5.5, dtmSpan * 0.24);

    // 1. DTM Hypsometric + Slope-Shaded Terrain Mesh
    const { geom: dtmGeom, triCount, xs, ys } = buildGridGeometry(
      surfaces,
      dtm,
      (_ix, _iy, idx, nz) => {
        const tElev = (dtm[idx] - dtmMin) / dtmSpan;
        const base = sampleStopRamp(TERRAIN_HYPSOMETRIC_STOPS, tElev);
        const slope = Math.min(1, Math.max(0, (1 - nz) * 2.4));
        const rockTone: RgbTuple = [0.44, 0.42, 0.39];
        return [
          base[0] * (1 - slope * 0.45) + rockTone[0] * (slope * 0.45),
          base[1] * (1 - slope * 0.45) + rockTone[1] * (slope * 0.45),
          base[2] * (1 - slope * 0.45) + rockTone[2] * (slope * 0.45),
        ];
      }
    );
    this.gridTriCount = triCount;
    this.dtmMat = new THREE.MeshStandardMaterial({
      vertexColors: true,
      roughness: 0.9,
      metalness: 0.03,
      side: THREE.DoubleSide,
      wireframe: dtmMode === "wireframe",
      clippingPlanes: this.clippingPlanes,
    });
    this.dtmMesh = new THREE.Mesh(dtmGeom, this.dtmMat);
    this.dtmMesh.receiveShadow = true;
    this.dtmMesh.visible = dtmMode !== "off";
    this.group.add(this.dtmMesh);

    // 2. 3D Geological Diorama Plinth (Subsurface Block)
    const { geom: plinthGeom, triCount: pTris } = buildGeologicalPlinth(
      surfaces,
      xs,
      ys,
      this.plinthBaseZ
    );
    this.plinthTriCount = pTris;
    this.plinthMat = new THREE.MeshStandardMaterial({
      vertexColors: true,
      roughness: 0.95,
      metalness: 0.02,
      side: THREE.DoubleSide,
      clippingPlanes: this.clippingPlanes,
    });
    this.plinthMesh = new THREE.Mesh(plinthGeom, this.plinthMat);
    this.plinthMesh.receiveShadow = true;
    this.plinthMesh.visible = dtmMode === "solid";
    this.group.add(this.plinthMesh);

    // 3. Dual-weight Topographic Contours (2m minor + 10m index)
    this.dtmMinorContours = buildContourSet(
      surfaces,
      2.0,
      10.0,
      0xe7e5e4,
      0.18,
      this.clippingPlanes
    );
    if (this.dtmMinorContours) {
      this.dtmMinorContours.visible = dtmMode !== "off";
      this.group.add(this.dtmMinorContours);
    }

    this.dtmMajorContours = buildContourSet(
      surfaces,
      10.0,
      null,
      0xfcd34d,
      0.44,
      this.clippingPlanes
    );
    if (this.dtmMajorContours) {
      this.dtmMajorContours.visible = dtmMode !== "off";
      this.group.add(this.dtmMajorContours);
    }

    // 4. DSM Canopy Surface Mesh colored by CHM height
    const { geom: dsmGeom } = buildGridGeometry(surfaces, dsm, (_ix, _iy, idx) => {
      const t = Math.max(0, Math.min(1, chm[idx] / chmMax));
      return sampleStopRamp(CHM_STOPS, t);
    });
    this.dsmMat = new THREE.MeshStandardMaterial({
      vertexColors: true,
      roughness: 0.62,
      metalness: 0.04,
      transparent: dsmMode !== "wireframe",
      opacity: dsmMode === "wireframe" ? 0.92 : 0.54,
      side: THREE.DoubleSide,
      wireframe: dsmMode === "wireframe",
      clippingPlanes: this.clippingPlanes,
    });
    this.dsmMesh = new THREE.Mesh(dsmGeom, this.dsmMat);
    this.dsmMesh.visible = dsmMode !== "off";
    this.group.add(this.dsmMesh);
  }

  public getPlinthBaseZ(): number {
    return this.plinthBaseZ;
  }

  public setDtmMode(mode: SurfaceDisplayMode): void {
    if (!this.dtmMesh || !this.dtmMat) return;
    this.dtmMesh.visible = mode !== "off";
    this.dtmMat.wireframe = mode === "wireframe";
    if (this.plinthMesh) {
      this.plinthMesh.visible = mode === "solid";
    }
    if (this.dtmMinorContours) {
      this.dtmMinorContours.visible = mode !== "off";
    }
    if (this.dtmMajorContours) {
      this.dtmMajorContours.visible = mode !== "off";
    }
  }

  public setDsmMode(mode: SurfaceDisplayMode): void {
    if (!this.dsmMesh || !this.dsmMat) return;
    this.dsmMesh.visible = mode !== "off";
    this.dsmMat.wireframe = mode === "wireframe";
    this.dsmMat.transparent = mode !== "wireframe";
    this.dsmMat.opacity = mode === "wireframe" ? 0.92 : 0.54;
    this.dsmMat.needsUpdate = true;
  }

  public getActiveTriangleCount(): number {
    let tris = 0;
    if (this.dtmMesh?.visible) tris += this.gridTriCount;
    if (this.plinthMesh?.visible) tris += this.plinthTriCount;
    if (this.dsmMesh?.visible) tris += this.gridTriCount;
    return tris;
  }

  public dispose(): void {
    if (this.dtmMesh) {
      this.dtmMesh.geometry.dispose();
      this.group.remove(this.dtmMesh);
      this.dtmMesh = null;
    }
    if (this.dtmMat) {
      this.dtmMat.dispose();
      this.dtmMat = null;
    }
    if (this.plinthMesh) {
      this.plinthMesh.geometry.dispose();
      this.group.remove(this.plinthMesh);
      this.plinthMesh = null;
    }
    if (this.plinthMat) {
      this.plinthMat.dispose();
      this.plinthMat = null;
    }
    for (const c of [this.dtmMinorContours, this.dtmMajorContours]) {
      if (c) {
        c.geometry.dispose();
        (c.material as THREE.Material).dispose();
        this.group.remove(c);
      }
    }
    this.dtmMinorContours = null;
    this.dtmMajorContours = null;
    if (this.dsmMesh) {
      this.dsmMesh.geometry.dispose();
      this.group.remove(this.dsmMesh);
      this.dsmMesh = null;
    }
    if (this.dsmMat) {
      this.dsmMat.dispose();
      this.dsmMat = null;
    }
  }
}
