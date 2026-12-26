"""LiDAR I/O, outlier filtering, ground classification, and coordinate centering."""

from __future__ import annotations

from dataclasses import dataclass
import io
from pathlib import Path
import laspy
import numpy as np
from scipy.ndimage import median_filter, minimum_filter
from scipy.spatial import cKDTree

from app.config import DEFAULT_CRS_EPSG, SOR_K_NEIGHBORS, SOR_STD_RATIO


class InvalidLidarDataError(ValueError):
    """Raised when an input LAS/LAZ file is unreadable, corrupt, or has too few valid points."""


@dataclass
class CleanedPointCloud:
    xyz_local: np.ndarray        # (N, 3) float64 with x,y centered and z shifted by z_ref
    intensity: np.ndarray        # (N,) float32 in [0, 1]
    classification: np.ndarray   # (N,) int32 ASPRS codes
    point_count_raw: int
    x_center: float
    y_center: float
    z_ref: float
    epsg: str


def _parse_las_epsg(las: laspy.LasData) -> str:
    """Safely extract EPSG string from LAS/LAZ VLRs, falling back to UTM 10N."""
    try:
        crs = las.header.parse_crs()
        if crs is not None:
            epsg_code = crs.to_epsg()
            if epsg_code:
                return f"EPSG:{epsg_code}"
    except Exception:
        pass
    return DEFAULT_CRS_EPSG


def statistical_outlier_removal(
    xyz: np.ndarray,
    k: int = SOR_K_NEIGHBORS,
    std_ratio: float = SOR_STD_RATIO,
) -> np.ndarray:
    """Return boolean mask keeping inlier points via k-NN mean distance thresholding."""
    n = len(xyz)
    if n <= k + 2:
        return np.ones(n, dtype=bool)
    tree = cKDTree(xyz)
    dists, _ = tree.query(xyz, k=k + 1, workers=-1)
    mean_dists = dists[:, 1:].mean(axis=1)
    mu = float(np.mean(mean_dists))
    sigma = float(np.std(mean_dists))
    if sigma < 1e-9:
        return np.ones(n, dtype=bool)
    threshold = mu + std_ratio * sigma
    return mean_dists <= threshold


def ensure_ground_classification(
    xyz: np.ndarray,
    classification: np.ndarray,
    cell_size: float = 3.0,
    ground_tol_m: float = 0.35,
) -> np.ndarray:
    """Ensure ASPRS Class 2 ground points exist; apply progressive grid min filter if missing."""
    cls = classification.copy()
    ground_count = int(np.sum(cls == 2))
    if len(xyz) == 0:
        return cls
    if ground_count >= max(10, int(0.01 * len(xyz))):
        return cls

    x = xyz[:, 0]
    y = xyz[:, 1]
    z = xyz[:, 2]
    x_min, y_min = float(x.min()), float(y.min())
    nx = max(1, int(np.ceil((x.max() - x_min) / cell_size)) + 1)
    ny = max(1, int(np.ceil((y.max() - y_min) / cell_size)) + 1)

    ix = np.clip(((x - x_min) / cell_size).astype(np.int32), 0, nx - 1)
    iy = np.clip(((y - y_min) / cell_size).astype(np.int32), 0, ny - 1)
    flat_idx = iy * nx + ix

    grid_min = np.full(nx * ny, np.inf, dtype=np.float64)
    np.minimum.at(grid_min, flat_idx, z)
    grid_2d = grid_min.reshape((ny, nx))

    valid_mask = np.isfinite(grid_2d)
    if not np.any(valid_mask):
        return cls

    # Fill empty cells using nearest valid minimum cell
    if not np.all(valid_mask):
        from scipy.ndimage import distance_transform_edt

        _, nearest_indices = distance_transform_edt(~valid_mask, return_indices=True)
        grid_2d = grid_2d[tuple(nearest_indices)]

    # Morphological opening-like smoothing to reject pits & low bushes
    smooth_ground = median_filter(minimum_filter(grid_2d, size=3), size=3)
    local_ground_z = smooth_ground[iy, ix]
    dz = z - local_ground_z

    cls = np.where(dz <= ground_tol_m, 2, np.where(dz <= 2.0, 3, np.where(dz <= 5.0, 4, 5)))
    return cls.astype(np.int32)


def _clean_las_object(
    las: laspy.LasData,
    source_name: str,
    sor_k: int = SOR_K_NEIGHBORS,
    sor_std: float = SOR_STD_RATIO,
) -> CleanedPointCloud:
    """Filter outliers, ensure ground class, normalize intensity, and center locally."""
    x = np.asarray(las.x, dtype=np.float64)
    y = np.asarray(las.y, dtype=np.float64)
    z = np.asarray(las.z, dtype=np.float64)

    raw_count = len(x)
    finite_mask = np.isfinite(x) & np.isfinite(y) & np.isfinite(z)
    if int(np.sum(finite_mask)) < 10:
        raise InvalidLidarDataError(
            f"Tệp LiDAR '{source_name}' chỉ có {int(np.sum(finite_mask))} điểm hợp lệ (yêu cầu tối thiểu 10 điểm)."
        )

    xyz = np.column_stack((x[finite_mask], y[finite_mask], z[finite_mask]))

    if hasattr(las, "intensity"):
        intensity_raw = np.asarray(las.intensity, dtype=np.float64)[finite_mask]
        if len(intensity_raw) > 10:
            p_low, p_high = np.percentile(intensity_raw, [1, 99])
        else:
            p_low, p_high = float(np.min(intensity_raw)), float(np.max(intensity_raw))
        denom = float(p_high - p_low)
        if denom <= 1e-6:
            intensity = np.full(len(xyz), 0.5, dtype=np.float32)
        else:
            intensity = np.clip((intensity_raw - p_low) / denom, 0.0, 1.0).astype(np.float32)
    else:
        intensity = np.full(len(xyz), 0.5, dtype=np.float32)

    if hasattr(las, "classification"):
        cls = np.asarray(las.classification, dtype=np.int32)[finite_mask]
    else:
        cls = np.zeros(len(xyz), dtype=np.int32)

    inlier_mask = statistical_outlier_removal(xyz, k=sor_k, std_ratio=sor_std)
    if int(np.sum(inlier_mask)) >= 10:
        xyz = xyz[inlier_mask]
        intensity = intensity[inlier_mask]
        cls = cls[inlier_mask]

    cls = ensure_ground_classification(xyz, cls)

    x_center = float(0.5 * (xyz[:, 0].min() + xyz[:, 0].max()))
    y_center = float(0.5 * (xyz[:, 1].min() + xyz[:, 1].max()))
    ground_pts = xyz[cls == 2]
    z_ref = float(np.min(ground_pts[:, 2])) if len(ground_pts) > 0 else float(np.min(xyz[:, 2]))

    xyz_local = np.empty_like(xyz, dtype=np.float64)
    xyz_local[:, 0] = xyz[:, 0] - x_center
    xyz_local[:, 1] = xyz[:, 1] - y_center
    xyz_local[:, 2] = xyz[:, 2] - z_ref

    epsg = _parse_las_epsg(las)

    return CleanedPointCloud(
        xyz_local=xyz_local,
        intensity=intensity,
        classification=cls,
        point_count_raw=raw_count,
        x_center=x_center,
        y_center=y_center,
        z_ref=z_ref,
        epsg=epsg,
    )


def load_and_clean_lidar_bytes(
    raw_bytes: bytes,
    source_name: str,
    sor_k: int = SOR_K_NEIGHBORS,
    sor_std: float = SOR_STD_RATIO,
) -> CleanedPointCloud:
    """Decode raw .las/.laz bytes directly in memory (zero runtime filesystem store)."""
    try:
        las = laspy.read(io.BytesIO(raw_bytes))
    except Exception as exc:
        raise InvalidLidarDataError(f"Không thể giải mã tệp LiDAR '{source_name}': {exc}") from exc
    return _clean_las_object(las, source_name=source_name, sor_k=sor_k, sor_std=sor_std)


def load_and_clean_lidar(
    las_path: Path,
    sor_k: int = SOR_K_NEIGHBORS,
    sor_std: float = SOR_STD_RATIO,
) -> CleanedPointCloud:
    """Read a .las/.laz file from disk, filter outliers, and center locally."""
    try:
        las = laspy.read(str(las_path))
    except Exception as exc:
        raise InvalidLidarDataError(f"Không thể giải mã tệp LiDAR '{las_path.name}': {exc}") from exc
    return _clean_las_object(las, source_name=las_path.name, sor_k=sor_k, sor_std=sor_std)
