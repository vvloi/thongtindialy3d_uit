import * as THREE from "three";
import type { PointCloudData, PointColorMode } from "../types/gis3d";
import {
  CHM_STOPS,
  ELEVATION_STOPS,
  classificationToRgb,
  sampleStopRamp,
  treeIdToRgb,
  type RgbTuple,
} from "../utils/colorRamps";

function createCirclePointTexture(): THREE.CanvasTexture {
  const size = 32;
  const canvas = document.createElement("canvas");
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext("2d")!;
  ctx.clearRect(0, 0, size, size);
  const grad = ctx.createRadialGradient(
    size * 0.5,
    size * 0.5,
    size * 0.08,
    size * 0.5,
    size * 0.5,
    size * 0.46
  );
  grad.addColorStop(0, "rgba(255,255,255,1)");
  grad.addColorStop(0.78, "rgba(245,248,252,0.96)");
  grad.addColorStop(1, "rgba(255,255,255,0)");
  ctx.fillStyle = grad;
  ctx.beginPath();
  ctx.arc(size / 2, size / 2, size * 0.46, 0, Math.PI * 2);
  ctx.fill();
  const tex = new THREE.CanvasTexture(canvas);
  tex.needsUpdate = true;
  return tex;
}

export class PointCloudLayer {
  public readonly group = new THREE.Group();
  private pointsMesh: THREE.Points | null = null;
  private material: THREE.PointsMaterial | null = null;
  private pointTexture: THREE.CanvasTexture | null = null;
  private data: PointCloudData | null = null;
  private zMin = 0;
  private zMax = 30;
  private chmMax = 30;

  constructor(private clippingPlanes: THREE.Plane[]) {
    this.group.name = "PointCloudLayer";
    this.pointTexture = createCirclePointTexture();
  }

  public load(
    data: PointCloudData,
    colorMode: PointColorMode,
    pointSize: number,
    visible: boolean
  ): void {
    this.dispose();
    this.data = data;

    const count = data.count;
    if (count === 0) return;

    let minZ = Infinity;
    let maxZ = -Infinity;
    let maxChm = 1.0;
    for (let i = 0; i < count; i++) {
      const z = data.positions[i * 3 + 2];
      if (z < minZ) minZ = z;
      if (z > maxZ) maxZ = z;
      if (data.z_norm[i] > maxChm) maxChm = data.z_norm[i];
    }
    this.zMin = Number.isFinite(minZ) ? minZ : 0;
    this.zMax = Number.isFinite(maxZ) && maxZ > minZ ? maxZ : this.zMin + 1;
    this.chmMax = Math.max(1.0, maxChm);

    const geometry = new THREE.BufferGeometry();
    geometry.setAttribute(
      "position",
      new THREE.Float32BufferAttribute(data.positions, 3)
    );
    const colors = new Float32Array(count * 3);
    this.fillColors(colors, colorMode);
    geometry.setAttribute("color", new THREE.BufferAttribute(colors, 3));
    geometry.computeBoundingSphere();

    if (!this.pointTexture) {
      this.pointTexture = createCirclePointTexture();
    }
    this.material = new THREE.PointsMaterial({
      size: pointSize,
      map: this.pointTexture,
      alphaTest: 0.42,
      vertexColors: true,
      sizeAttenuation: true,
      clippingPlanes: this.clippingPlanes,
    });

    this.pointsMesh = new THREE.Points(geometry, this.material);
    this.pointsMesh.frustumCulled = false;
    this.group.add(this.pointsMesh);
    this.group.visible = visible;
  }

  public setColorMode(mode: PointColorMode): void {
    if (!this.pointsMesh || !this.data) return;
    const colorAttr = this.pointsMesh.geometry.getAttribute(
      "color"
    ) as THREE.BufferAttribute;
    this.fillColors(colorAttr.array as Float32Array, mode);
    colorAttr.needsUpdate = true;
  }

  public setPointSize(size: number): void {
    if (this.material) {
      this.material.size = size;
    }
  }

  public setVisible(visible: boolean): void {
    this.group.visible = visible;
  }

  public getPointCount(): number {
    return this.group.visible && this.data ? this.data.count : 0;
  }

  private fillColors(out: Float32Array, mode: PointColorMode): void {
    if (!this.data) return;
    const { count, positions, z_norm, classification, intensity, tree_ids } =
      this.data;

    for (let i = 0; i < count; i++) {
      let rgb: RgbTuple;
      if (mode === "chm") {
        rgb = sampleStopRamp(CHM_STOPS, z_norm[i] / this.chmMax);
      } else if (mode === "elevation") {
        const z = positions[i * 3 + 2];
        rgb = sampleStopRamp(
          ELEVATION_STOPS,
          (z - this.zMin) / (this.zMax - this.zMin)
        );
      } else if (mode === "classification") {
        rgb = classificationToRgb(classification[i]);
      } else if (mode === "intensity") {
        const inten = Math.max(0.1, Math.min(1, intensity[i]));
        rgb = [inten * 0.86, inten * 0.94, inten];
      } else {
        rgb = treeIdToRgb(tree_ids[i]);
      }

      const o = i * 3;
      out[o] = rgb[0];
      out[o + 1] = rgb[1];
      out[o + 2] = rgb[2];
    }
  }

  public dispose(): void {
    if (this.pointsMesh) {
      this.pointsMesh.geometry.dispose();
      this.group.remove(this.pointsMesh);
      this.pointsMesh = null;
    }
    if (this.material) {
      this.material.dispose();
      this.material = null;
    }
    this.data = null;
  }

  public destroy(): void {
    this.dispose();
    if (this.pointTexture) {
      this.pointTexture.dispose();
      this.pointTexture = null;
    }
  }
}
