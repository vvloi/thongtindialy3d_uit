import * as THREE from "three";
import { Tree } from "@dgreenheck/ez-tree";
import type { BiomeMode } from "../types/gis3d";

export interface TreeArchetypeVariant {
  branchesGeom: THREE.BufferGeometry;
  leavesGeom: THREE.BufferGeometry;
  branchTris: number;
  leafTris: number;
  totalTris: number;
}

export interface BiomeArchetypeSet {
  lod2Variants: TreeArchetypeVariant[];
  lod3Variants: TreeArchetypeVariant[];
  barkMat: THREE.MeshStandardMaterial;
  leafMats: THREE.MeshStandardMaterial[];
}

function countGeometryTris(geom: THREE.BufferGeometry): number {
  if (geom.index) {
    return Math.round(geom.index.count / 3);
  }
  const pos = geom.getAttribute("position");
  return pos ? Math.round(pos.count / 3) : 0;
}

function normalizeZUpPair(
  branchesGeom: THREE.BufferGeometry,
  leavesGeom: THREE.BufferGeometry
): void {
  // Convert @dgreenheck/ez-tree (+Y up) into GIS Z-up (+Z elevation)
  branchesGeom.rotateX(Math.PI / 2);
  leavesGeom.rotateX(Math.PI / 2);

  let minZ = Infinity;
  let maxZ = -Infinity;
  let maxRadius = 0.25;

  for (const geom of [branchesGeom, leavesGeom]) {
    const pos = geom.getAttribute("position") as THREE.BufferAttribute | undefined;
    if (!pos) continue;
    for (let i = 0; i < pos.count; i++) {
      const x = pos.getX(i);
      const y = pos.getY(i);
      const z = pos.getZ(i);
      if (z < minZ) minZ = z;
      if (z > maxZ) maxZ = z;
      const r = Math.hypot(x, y);
      if (r > maxRadius) maxRadius = r;
    }
  }

  if (Number.isFinite(minZ) && Math.abs(minZ) > 1e-4) {
    branchesGeom.translate(0, 0, -minZ);
    leavesGeom.translate(0, 0, -minZ);
    maxZ -= minZ;
  }

  const invXY = 1.0 / Math.max(0.5, maxRadius);
  const invZ = 1.0 / Math.max(1.0, maxZ);
  branchesGeom.scale(invXY, invXY, invZ);
  leavesGeom.scale(invXY, invXY, invZ);

  branchesGeom.computeVertexNormals();
  branchesGeom.computeBoundingSphere();
  leavesGeom.computeVertexNormals();
  leavesGeom.computeBoundingSphere();
}

export class ProceduralTreePool {
  private readonly pools = new Map<BiomeMode, BiomeArchetypeSet>();

  constructor(private readonly clippingPlanes: THREE.Plane[]) {}

  public getBiomePool(biome: BiomeMode): BiomeArchetypeSet {
    const cached = this.pools.get(biome);
    if (cached) return cached;

    const built =
      biome === "conifer" ? this.buildConiferPool() : this.buildBroadleafPool();
    this.pools.set(biome, built);
    return built;
  }

  private buildConiferPool(): BiomeArchetypeSet {
    const seeds = [13977, 28411, 44166];
    const lod2Variants: TreeArchetypeVariant[] = [];
    const lod3Variants: TreeArchetypeVariant[] = [];

    let sampleBarkMat: THREE.MeshPhongMaterial | null = null;
    let sampleLeafMat: THREE.MeshPhongMaterial | null = null;

    for (let i = 0; i < seeds.length; i++) {
      const presetName = i === 2 ? "Pine Large" : "Pine Medium";

      // LOD2: Mid-poly botanical evergreen (~500 tris)
      const t2 = new Tree();
      t2.loadPreset(presetName);
      t2.options.seed = seeds[i];
      t2.options.branch.levels = 1;
      t2.options.branch.children[0] = 13;
      t2.options.branch.sections[0] = 5;
      t2.options.branch.sections[1] = 3;
      t2.options.branch.segments[0] = 6;
      t2.options.branch.segments[1] = 3;
      t2.options.leaves.count = 5;
      t2.options.leaves.size = 4.6;
      t2.options.leaves.billboard = "double";
      t2.generate();

      if (!sampleBarkMat) {
        sampleBarkMat = t2.branchesMesh.material as THREE.MeshPhongMaterial;
        sampleLeafMat = t2.leavesMesh.material as THREE.MeshPhongMaterial;
      }

      const b2 = t2.branchesMesh.geometry.clone();
      const l2 = t2.leavesMesh.geometry.clone();
      normalizeZUpPair(b2, l2);
      const bt2 = countGeometryTris(b2);
      const lt2 = countGeometryTris(l2);
      lod2Variants.push({
        branchesGeom: b2,
        leavesGeom: l2,
        branchTris: bt2,
        leafTris: lt2,
        totalTris: bt2 + lt2,
      });
      t2.branchesMesh.geometry.dispose();
      t2.leavesMesh.geometry.dispose();
      if (i > 0) {
        (t2.branchesMesh.material as THREE.Material).dispose();
        (t2.leavesMesh.material as THREE.Material).dispose();
      }

      // LOD3: High-detail botanical evergreen (~2,050 tris before LiDAR hull)
      const t3 = new Tree();
      t3.loadPreset(presetName);
      t3.options.seed = seeds[i] + 107;
      t3.options.branch.levels = 1;
      t3.options.branch.children[0] = 28;
      t3.options.branch.sections[0] = 8;
      t3.options.branch.sections[1] = 5;
      t3.options.branch.segments[0] = 7;
      t3.options.branch.segments[1] = 4;
      t3.options.leaves.count = 8;
      t3.options.leaves.size = 3.5;
      t3.options.leaves.billboard = "double";
      t3.generate();

      const b3 = t3.branchesMesh.geometry.clone();
      const l3 = t3.leavesMesh.geometry.clone();
      normalizeZUpPair(b3, l3);
      const bt3 = countGeometryTris(b3);
      const lt3 = countGeometryTris(l3);
      lod3Variants.push({
        branchesGeom: b3,
        leavesGeom: l3,
        branchTris: bt3,
        leafTris: lt3,
        totalTris: bt3 + lt3,
      });
      t3.branchesMesh.geometry.dispose();
      t3.leavesMesh.geometry.dispose();
      (t3.branchesMesh.material as THREE.Material).dispose();
      (t3.leavesMesh.material as THREE.Material).dispose();
    }

    const barkMat = this.createPbrBarkMaterial(sampleBarkMat, 0xd6c5b3);
    const coniferTints = [0xcfe8c9, 0xb8dec0, 0xdcebc2, 0xa8d4b8];
    const leafMats = coniferTints.map((hex) =>
      this.createPbrLeafMaterial(sampleLeafMat, hex, 0.34)
    );

    sampleBarkMat?.dispose();
    sampleLeafMat?.dispose();

    return { lod2Variants, lod3Variants, barkMat, leafMats };
  }

  private buildBroadleafPool(): BiomeArchetypeSet {
    const configs: Array<{ preset: string; seed: number }> = [
      { preset: "Oak Medium", seed: 35729 },
      { preset: "Ash Large", seed: 29919 },
      { preset: "Oak Large", seed: 51423 },
    ];
    const lod2Variants: TreeArchetypeVariant[] = [];
    const lod3Variants: TreeArchetypeVariant[] = [];

    let sampleBarkMat: THREE.MeshPhongMaterial | null = null;
    let sampleLeafMat: THREE.MeshPhongMaterial | null = null;

    for (let i = 0; i < configs.length; i++) {
      const { preset, seed } = configs[i];

      // LOD2: Mid-poly spreading broadleaf (~620 tris)
      const t2 = new Tree();
      t2.loadPreset(preset);
      t2.options.seed = seed;
      t2.options.branch.levels = 2;
      t2.options.branch.children[0] = 5;
      t2.options.branch.children[1] = 3;
      t2.options.branch.sections[0] = 5;
      t2.options.branch.sections[1] = 4;
      t2.options.branch.sections[2] = 3;
      t2.options.branch.segments[0] = 6;
      t2.options.branch.segments[1] = 4;
      t2.options.branch.segments[2] = 3;
      t2.options.leaves.type = "oak";
      t2.options.leaves.count = 6;
      t2.options.leaves.size = 5.0;
      t2.options.leaves.billboard = "double";
      t2.generate();

      if (!sampleBarkMat) {
        sampleBarkMat = t2.branchesMesh.material as THREE.MeshPhongMaterial;
        sampleLeafMat = t2.leavesMesh.material as THREE.MeshPhongMaterial;
      }

      const b2 = t2.branchesMesh.geometry.clone();
      const l2 = t2.leavesMesh.geometry.clone();
      normalizeZUpPair(b2, l2);
      const bt2 = countGeometryTris(b2);
      const lt2 = countGeometryTris(l2);
      lod2Variants.push({
        branchesGeom: b2,
        leavesGeom: l2,
        branchTris: bt2,
        leafTris: lt2,
        totalTris: bt2 + lt2,
      });
      t2.branchesMesh.geometry.dispose();
      t2.leavesMesh.geometry.dispose();
      if (i > 0) {
        (t2.branchesMesh.material as THREE.Material).dispose();
        (t2.leavesMesh.material as THREE.Material).dispose();
      }

      // LOD3: High-detail multi-limb tropical/broadleaf (~2,150 tris before LiDAR hull)
      const t3 = new Tree();
      t3.loadPreset(preset);
      t3.options.seed = seed + 311;
      t3.options.branch.levels = 3;
      t3.options.branch.children[0] = 6;
      t3.options.branch.children[1] = 4;
      t3.options.branch.children[2] = 2;
      t3.options.branch.sections[0] = 7;
      t3.options.branch.sections[1] = 5;
      t3.options.branch.sections[2] = 4;
      t3.options.branch.sections[3] = 3;
      t3.options.branch.segments[0] = 7;
      t3.options.branch.segments[1] = 5;
      t3.options.branch.segments[2] = 4;
      t3.options.branch.segments[3] = 3;
      t3.options.leaves.type = "oak";
      t3.options.leaves.count = 6;
      t3.options.leaves.size = 4.2;
      t3.options.leaves.billboard = "double";
      t3.generate();

      const b3 = t3.branchesMesh.geometry.clone();
      const l3 = t3.leavesMesh.geometry.clone();
      normalizeZUpPair(b3, l3);
      const bt3 = countGeometryTris(b3);
      const lt3 = countGeometryTris(l3);
      lod3Variants.push({
        branchesGeom: b3,
        leavesGeom: l3,
        branchTris: bt3,
        leafTris: lt3,
        totalTris: bt3 + lt3,
      });
      t3.branchesMesh.geometry.dispose();
      t3.leavesMesh.geometry.dispose();
      (t3.branchesMesh.material as THREE.Material).dispose();
      (t3.leavesMesh.material as THREE.Material).dispose();
    }

    const barkMat = this.createPbrBarkMaterial(sampleBarkMat, 0xcabaa8);
    const broadleafTints = [0xc9e8b5, 0xb2dfab, 0xdbe9a8, 0x9bd2a4];
    const leafMats = broadleafTints.map((hex) =>
      this.createPbrLeafMaterial(sampleLeafMat, hex, 0.44)
    );

    sampleBarkMat?.dispose();
    sampleLeafMat?.dispose();

    return { lod2Variants, lod3Variants, barkMat, leafMats };
  }

  private createPbrBarkMaterial(
    src: THREE.MeshPhongMaterial | null,
    tintHex: number
  ): THREE.MeshStandardMaterial {
    const srcAny = src as unknown as {
      map?: THREE.Texture | null;
      normalMap?: THREE.Texture | null;
      aoMap?: THREE.Texture | null;
      roughnessMap?: THREE.Texture | null;
    } | null;

    return new THREE.MeshStandardMaterial({
      color: tintHex,
      map: srcAny?.map ?? null,
      normalMap: srcAny?.normalMap ?? null,
      aoMap: srcAny?.aoMap ?? null,
      roughnessMap: srcAny?.roughnessMap ?? null,
      roughness: 0.9,
      metalness: 0.02,
      clippingPlanes: this.clippingPlanes,
    });
  }

  private createPbrLeafMaterial(
    src: THREE.MeshPhongMaterial | null,
    tintHex: number,
    alphaTest: number
  ): THREE.MeshStandardMaterial {
    return new THREE.MeshStandardMaterial({
      color: tintHex,
      map: src?.map ?? null,
      alphaTest,
      side: THREE.DoubleSide,
      roughness: 0.66,
      metalness: 0.02,
      clippingPlanes: this.clippingPlanes,
    });
  }

  public destroy(): void {
    for (const pool of this.pools.values()) {
      for (const v of pool.lod2Variants) {
        v.branchesGeom.dispose();
        v.leavesGeom.dispose();
      }
      for (const v of pool.lod3Variants) {
        v.branchesGeom.dispose();
        v.leavesGeom.dispose();
      }
      pool.barkMat.dispose();
      for (const m of pool.leafMats) {
        m.dispose();
      }
    }
    this.pools.clear();
  }
}
