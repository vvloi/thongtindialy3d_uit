"""4-Level of Detail (LOD0 - LOD3) 3D tree geometry builder aligned with CityGML."""

from __future__ import annotations

import numpy as np
from scipy.spatial import ConvexHull, QhullError

from app.schemas import Lod2Params, Lod3Mesh, TreeLodGeometry
from app.pipeline.tree_segmentation import SegmentedTree


def _subdivide_mesh(
    verts: np.ndarray,
    faces: np.ndarray,
    crown_center: np.ndarray,
    radial_blend: float = 0.08,
) -> tuple[np.ndarray, np.ndarray]:
    """Split each triangle into 4 sub-triangles to refine coarse hulls smoothly."""
    edge_midpoints: dict[tuple[int, int], int] = {}
    new_verts = verts.tolist()
    new_faces: list[list[int]] = []

    def get_midpoint(i1: int, i2: int) -> int:
        key = (i1, i2) if i1 < i2 else (i2, i1)
        if key in edge_midpoints:
            return edge_midpoints[key]
        p1 = verts[i1]
        p2 = verts[i2]
        mid = 0.5 * (p1 + p2)
        if radial_blend > 0.0:
            # Slightly inflate midpoints outward from crown center for organic canopy rounding
            r1 = float(np.linalg.norm(p1 - crown_center))
            r2 = float(np.linalg.norm(p2 - crown_center))
            vec = mid - crown_center
            norm = float(np.linalg.norm(vec))
            if norm > 1e-6:
                target_r = 0.5 * (r1 + r2)
                mid = crown_center + vec * (1.0 - radial_blend + radial_blend * (target_r / norm))
        idx = len(new_verts)
        new_verts.append(mid.tolist())
        edge_midpoints[key] = idx
        return idx

    for f in faces:
        a, b, c = int(f[0]), int(f[1]), int(f[2])
        ab = get_midpoint(a, b)
        bc = get_midpoint(b, c)
        ca = get_midpoint(c, a)
        new_faces.extend(
            [
                [a, ab, ca],
                [b, bc, ab],
                [c, ca, bc],
                [ab, bc, ca],
            ]
        )

    return np.asarray(new_verts, dtype=np.float64), np.asarray(new_faces, dtype=np.int32)


def _orient_faces_outward(
    verts: np.ndarray,
    faces: np.ndarray,
    center: np.ndarray,
) -> np.ndarray:
    """Ensure every triangle's counter-clockwise normal points outward from crown center."""
    oriented = faces.copy()
    v0 = verts[oriented[:, 0]]
    v1 = verts[oriented[:, 1]]
    v2 = verts[oriented[:, 2]]
    normals = np.cross(v1 - v0, v2 - v0)
    centroids = (v0 + v1 + v2) / 3.0
    dots = np.sum(normals * (centroids - center), axis=1)
    flip = dots < 0
    if np.any(flip):
        oriented[flip, 1], oriented[flip, 2] = oriented[flip, 2], oriented[flip, 1]
    return oriented


def _fallback_octa_crown(
    rx: float,
    ry: float,
    z_low: float,
    z_high: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Generate a 128-triangle organic polyhedral crown when LiDAR points are sparse."""
    # Unit octahedron
    verts = np.array(
        [
            [1.0, 0.0, 0.0],
            [-1.0, 0.0, 0.0],
            [0.0, 1.0, 0.0],
            [0.0, -1.0, 0.0],
            [0.0, 0.0, 1.0],
            [0.0, 0.0, -1.0],
        ],
        dtype=np.float64,
    )
    faces = np.array(
        [
            [0, 2, 4],
            [2, 1, 4],
            [1, 3, 4],
            [3, 0, 4],
            [2, 0, 5],
            [1, 2, 5],
            [3, 1, 5],
            [0, 3, 5],
        ],
        dtype=np.int32,
    )
    origin = np.zeros(3, dtype=np.float64)
    # 2 subdivisions -> 8 * 4 * 4 = 128 triangles
    for _ in range(2):
        verts, faces = _subdivide_mesh(verts, faces, origin, radial_blend=0.0)
        norms = np.linalg.norm(verts, axis=1, keepdims=True)
        verts = verts / np.maximum(norms, 1e-8)

    z_mid = 0.5 * (z_low + z_high)
    rz = max(0.5, 0.5 * (z_high - z_low))
    verts[:, 0] *= rx
    verts[:, 1] *= ry
    verts[:, 2] = z_mid + verts[:, 2] * rz
    center = np.array([0.0, 0.0, z_mid], dtype=np.float64)
    faces = _orient_faces_outward(verts, faces, center)
    return verts, faces


def _build_lod3_crown_mesh(
    tree: SegmentedTree,
    xyz_local: np.ndarray,
    z_norm: np.ndarray,
) -> Lod3Mesh:
    """Reconstruct detailed 3D ConvexHull mesh from tree's LiDAR crown points (relative to tree base)."""
    pts_idx = tree.point_indices
    rx = max(0.6, 0.5 * tree.crown_diameter_m)
    z_low = max(0.5, tree.crown_base_m)
    z_high = max(z_low + 0.8, tree.height_m)

    verts: np.ndarray | None = None
    faces: np.ndarray | None = None

    if len(pts_idx) >= 8:
        pts_rel = xyz_local[pts_idx].copy()
        pts_zn = z_norm[pts_idx]
        # Shift XY relative to tree stem (tree.x, tree.y) and Z relative to tree ground z_base
        pts_rel[:, 0] -= tree.x
        pts_rel[:, 1] -= tree.y
        pts_rel[:, 2] = pts_zn

        crown_mask = pts_rel[:, 2] >= max(0.5, 0.75 * tree.crown_base_m)
        crown_pts = pts_rel[crown_mask]
        if len(crown_pts) < 8:
            crown_pts = pts_rel

        # Cap hull input points for fast, bounded triangle budget
        if len(crown_pts) > 120:
            rng = np.random.default_rng(tree.tree_id + 100)
            sel = rng.choice(len(crown_pts), size=120, replace=False)
            crown_pts = crown_pts[sel]

        # Add small deterministic jitter only if points are nearly coplanar in Z or XY
        if len(crown_pts) >= 8:
            try:
                hull = ConvexHull(crown_pts)
                used_idx = np.unique(hull.simplices.ravel())
                inv_remap = np.empty(len(crown_pts), dtype=np.int32)
                inv_remap[used_idx] = np.arange(len(used_idx), dtype=np.int32)
                verts = crown_pts[used_idx]
                faces = inv_remap[hull.simplices]
                center = np.mean(verts, axis=0)
                faces = _orient_faces_outward(verts, faces, center)
                # Ensure LOD3 consistently exceeds LOD2 detail (>= 128 triangles)
                while len(faces) < 128:
                    verts, faces = _subdivide_mesh(verts, faces, center, radial_blend=0.12)
                    faces = _orient_faces_outward(verts, faces, center)
                # Cap excessive subdivision if a tree produced > 600 faces
                if len(faces) > 600:
                    verts, faces = _fallback_octa_crown(rx, rx, z_low, z_high)
            except QhullError:
                verts = None
                faces = None

    if verts is None or faces is None:
        verts, faces = _fallback_octa_crown(rx, rx, z_low, z_high)

    # Compact flat lists rounded to 3 decimals for fast JSON/WebGL upload
    verts_flat = [round(float(v), 3) for v in verts.ravel()]
    faces_flat = [int(f) for f in faces.ravel()]
    return Lod3Mesh(vertices=verts_flat, faces=faces_flat)


def generate_tree_lods(
    trees: list[SegmentedTree],
    xyz_local: np.ndarray,
    z_norm: np.ndarray,
    dbh_map: dict[int, float],
    biome: str,
) -> dict[int, TreeLodGeometry]:
    """Generate CityGML-inspired LOD0..LOD3 geometry definitions for all segmented trees."""
    crown_shape = "cone" if biome == "conifer" else "ellipsoid"
    result: dict[int, TreeLodGeometry] = {}

    for tree in trees:
        dbh_cm = dbh_map.get(tree.tree_id, max(6.0, 1.2 * tree.height_m))
        trunk_radius = float(np.clip((dbh_cm / 100.0) * 0.5, 0.06, 0.65))
        crown_radius = float(max(0.45, 0.5 * tree.crown_diameter_m))

        lod2 = Lod2Params(
            trunk_radius=round(trunk_radius, 3),
            crown_base_m=round(tree.crown_base_m, 3),
            crown_radius=round(crown_radius, 3),
            crown_shape=crown_shape,
        )
        lod3 = _build_lod3_crown_mesh(tree, xyz_local, z_norm)

        result[tree.tree_id] = TreeLodGeometry(
            lod0_polygon=tree.lod0_polygon,
            lod2_params=lod2,
            lod3_mesh=lod3,
        )

    return result
