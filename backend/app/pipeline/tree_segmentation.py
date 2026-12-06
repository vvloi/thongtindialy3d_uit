"""Individual Tree Detection & Segmentation (Variable Window Maxima + Watershed)."""

from __future__ import annotations

from dataclasses import dataclass
import numpy as np
from scipy.ndimage import find_objects, gaussian_filter
from shapely.geometry import Polygon
from skimage.measure import find_contours
from skimage.segmentation import watershed

from app.pipeline.surface_models import SurfaceModels


@dataclass
class SegmentedTree:
    tree_id: int
    x: float
    y: float
    z_base: float
    top_z: float
    height_m: float
    crown_base_m: float
    crown_area_m2: float
    crown_diameter_m: float
    crown_volume_m3: float
    lod0_polygon: list[list[float]]
    point_indices: np.ndarray


@dataclass
class SegmentationResult:
    labels_2d: np.ndarray       # (ny, nx) int32 tree_id (0 = background)
    point_tree_ids: np.ndarray  # (N,) int32 (-1 = non-tree / ground)
    trees: list[SegmentedTree]


def _variable_window_radius_m(height_m: float) -> float:
    """Adaptive search radius (m) scaling with tree height (Popescu & Wynne, 2004)."""
    return max(1.2, 0.85 + 0.055 * height_m)


def _extract_crown_polygon_from_patch(
    patch_mask: np.ndarray,
    r0: int,
    c0: int,
    x_min: float,
    y_min: float,
    grid_res: float,
    cx: float,
    cy: float,
) -> list[list[float]]:
    """Extract a clean <=12-vertex counter-clockwise 2D crown polygon from a binary patch."""
    padded = np.pad(patch_mask.astype(np.uint8), 1, mode="constant", constant_values=0)
    contours = find_contours(padded, 0.5)
    if contours:
        longest = max(contours, key=len)
        # Convert padded pixel coords back to world local XY
        pts_xy = [
            (
                x_min + (c0 + float(col) - 1.0) * grid_res,
                y_min + (r0 + float(row) - 1.0) * grid_res,
            )
            for row, col in longest
        ]
        if len(pts_xy) >= 4:
            poly = Polygon(pts_xy)
            if not poly.is_valid:
                poly = poly.buffer(0)
            if poly.geom_type == "MultiPolygon":
                poly = max(poly.geoms, key=lambda g: g.area)
            if poly.geom_type == "Polygon" and not poly.is_empty:
                simplified = poly.simplify(grid_res * 0.45, preserve_topology=True)
                tol = grid_res * 0.65
                while (
                    simplified.geom_type == "Polygon"
                    and len(simplified.exterior.coords) > 13
                    and tol < grid_res * 8.0
                ):
                    simplified = simplified.simplify(tol, preserve_topology=True)
                    tol *= 1.4
                if simplified.geom_type == "Polygon" and len(simplified.exterior.coords) >= 4:
                    coords = list(simplified.exterior.coords)[:-1]
                    if len(coords) > 12:
                        step_idx = np.linspace(0, len(coords) - 1, 12, dtype=int)
                        coords = [coords[i] for i in step_idx]
                    check_poly = Polygon(coords)
                    if not check_poly.is_valid or check_poly.area <= 0.05:
                        hull = poly.convex_hull.simplify(grid_res * 0.45, preserve_topology=True)
                        if hull.geom_type == "Polygon" and len(hull.exterior.coords) >= 4:
                            coords = list(hull.exterior.coords)[:-1]
                            if len(coords) > 12:
                                step_idx = np.linspace(0, len(coords) - 1, 12, dtype=int)
                                coords = [coords[i] for i in step_idx]
                            check_poly = Polygon(coords)
                    if check_poly.is_valid and check_poly.area > 0.01:
                        if not check_poly.exterior.is_ccw:
                            coords = list(reversed(coords))
                        return [[round(float(px), 3), round(float(py), 3)] for px, py in coords]

    # Fallback octagon around tree center
    r = max(grid_res, 0.8)
    angles = np.linspace(0, 2 * np.pi, 8, endpoint=False)
    return [[round(float(cx + r * np.cos(a)), 3), round(float(cy + r * np.sin(a)), 3)] for a in angles]


def segment_individual_trees(
    xyz_local: np.ndarray,
    surfaces: SurfaceModels,
    min_tree_height: float = 2.0,
) -> SegmentationResult:
    """Detect treetops using Variable Window Filter and delineate crowns via Watershed."""
    chm = surfaces.chm
    dtm = surfaces.dtm
    grid_res = surfaces.grid_res
    ny, nx = chm.shape

    sigma_px = max(0.55, 0.40 / grid_res)
    chm_smooth = gaussian_filter(chm, sigma=sigma_px)

    # 1. Variable Window Local Maxima Detection
    candidate_mask = chm_smooth >= min_tree_height
    cand_y, cand_x = np.where(candidate_mask)
    cand_h = chm_smooth[cand_y, cand_x]
    order = np.argsort(-cand_h)  # tallest candidates first

    markers = np.zeros((ny, nx), dtype=np.int32)
    suppressed = np.zeros((ny, nx), dtype=bool)
    marker_coords: dict[int, tuple[int, int]] = {}
    marker_id = 0

    for idx in order:
        ry = int(cand_y[idx])
        rx = int(cand_x[idx])
        if suppressed[ry, rx]:
            continue

        h_val = float(cand_h[idx])
        r_m = _variable_window_radius_m(h_val)
        r_px = max(1, int(np.ceil(r_m / grid_res)))

        y0 = max(0, ry - r_px)
        y1 = min(ny, ry + r_px + 1)
        x0 = max(0, rx - r_px)
        x1 = min(nx, rx + r_px + 1)

        yy, xx = np.ogrid[y0:y1, x0:x1]
        disk = ((yy - ry) ** 2 + (xx - rx) ** 2) * (grid_res ** 2) <= (r_m ** 2)

        patch = chm_smooth[y0:y1, x0:x1]
        if h_val >= float(np.max(patch[disk])) - 1e-6:
            marker_id += 1
            markers[ry, rx] = marker_id
            marker_coords[marker_id] = (ry, rx)
            suppressed[y0:y1, x0:x1] |= disk

    if marker_id == 0:
        return SegmentationResult(
            labels_2d=np.zeros((ny, nx), dtype=np.int32),
            point_tree_ids=np.full(len(xyz_local), -1, dtype=np.int32),
            trees=[],
        )

    # 2. Marker-Controlled Watershed on inverted smoothed CHM
    crown_mask = chm_smooth >= max(0.8, 0.45 * min_tree_height)
    raw_labels = watershed(-chm_smooth, markers=markers, mask=crown_mask)

    # 3. Assign each LiDAR point to a watershed cell (only above-ground vegetation points)
    px_ix = np.clip(np.round((xyz_local[:, 0] - surfaces.x_min) / grid_res).astype(np.int32), 0, nx - 1)
    px_iy = np.clip(np.round((xyz_local[:, 1] - surfaces.y_min) / grid_res).astype(np.int32), 0, ny - 1)
    raw_pt_labels = raw_labels[px_iy, px_ix]
    raw_pt_labels = np.where(surfaces.z_norm >= 0.5, raw_pt_labels, 0)

    # Group point indices by raw label
    pts_by_label: dict[int, list[int]] = {}
    for p_idx, lbl in enumerate(raw_pt_labels):
        if lbl > 0:
            pts_by_label.setdefault(int(lbl), []).append(p_idx)

    # 4. Filter valid trees & build re-indexed clean tree objects using O(N) find_objects
    clean_labels_2d = np.zeros((ny, nx), dtype=np.int32)
    point_tree_ids = np.full(len(xyz_local), -1, dtype=np.int32)
    trees: list[SegmentedTree] = []
    min_crown_area = max(0.75, 2.0 * (grid_res ** 2))

    slices = find_objects(raw_labels)
    next_tree_id = 0

    for raw_lbl in range(1, marker_id + 1):
        sl = slices[raw_lbl - 1] if raw_lbl - 1 < len(slices) else None
        if sl is None:
            continue
        sy, sx = sl
        patch_labels = raw_labels[sy, sx]
        patch_mask = patch_labels == raw_lbl
        p_rows, p_cols = np.where(patch_mask)
        if len(p_rows) == 0:
            continue

        crown_area = float(len(p_rows) * (grid_res ** 2))
        if crown_area < min_crown_area:
            continue

        rows = p_rows + sy.start
        cols = p_cols + sx.start

        pt_indices = np.asarray(pts_by_label.get(raw_lbl, []), dtype=np.int32)
        if len(pt_indices) > 0:
            tree_z_norm = surfaces.z_norm[pt_indices]
            max_idx = int(np.argmax(tree_z_norm))
            top_pt_idx = int(pt_indices[max_idx])
            height_m = float(tree_z_norm[max_idx])
            tx = float(xyz_local[top_pt_idx, 0])
            ty = float(xyz_local[top_pt_idx, 1])
        else:
            ry_m, rx_m = marker_coords[raw_lbl]
            tx = float(surfaces.x_min + rx_m * grid_res)
            ty = float(surfaces.y_min + ry_m * grid_res)
            height_m = float(np.max(chm[rows, cols]))

        if height_m < min_tree_height:
            continue

        next_tree_id += 1
        clean_labels_2d[rows, cols] = next_tree_id
        if len(pt_indices) > 0:
            point_tree_ids[pt_indices] = next_tree_id

        # Ground elevation at tree stem location
        stem_ix = int(np.clip(round((tx - surfaces.x_min) / grid_res), 0, nx - 1))
        stem_iy = int(np.clip(round((ty - surfaces.y_min) / grid_res), 0, ny - 1))
        z_base = float(dtm[stem_iy, stem_ix])

        # Crown base height from point vertical distribution
        if len(pt_indices) >= 5:
            veg_zn = surfaces.z_norm[pt_indices]
            veg_zn = veg_zn[veg_zn >= 0.8]
            if len(veg_zn) >= 4:
                cb_raw = float(np.percentile(veg_zn, 15))
            else:
                cb_raw = 0.28 * height_m
        else:
            cb_raw = 0.28 * height_m
        crown_base_m = float(np.clip(cb_raw, 0.15 * height_m, 0.60 * height_m))

        crown_diameter_m = float(2.0 * np.sqrt(crown_area / np.pi))
        crown_vol = float(
            np.sum(np.clip(chm[rows, cols] - crown_base_m, 0.0, None)) * (grid_res ** 2)
        )
        if crown_vol < 0.2:
            crown_vol = float((1.0 / 3.0) * crown_area * max(0.5, height_m - crown_base_m))

        poly = _extract_crown_polygon_from_patch(
            patch_mask, sy.start, sx.start, surfaces.x_min, surfaces.y_min, grid_res, tx, ty
        )

        trees.append(
            SegmentedTree(
                tree_id=next_tree_id,
                x=tx,
                y=ty,
                z_base=z_base,
                top_z=z_base + height_m,
                height_m=height_m,
                crown_base_m=crown_base_m,
                crown_area_m2=crown_area,
                crown_diameter_m=crown_diameter_m,
                crown_volume_m3=crown_vol,
                lod0_polygon=poly,
                point_indices=pt_indices,
            )
        )

    return SegmentationResult(
        labels_2d=clean_labels_2d,
        point_tree_ids=point_tree_ids,
        trees=trees,
    )
