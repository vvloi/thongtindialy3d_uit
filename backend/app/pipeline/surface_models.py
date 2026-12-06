"""Surface model interpolation (DTM, Pit-free DSM, CHM) and point height normalization."""

from __future__ import annotations

from dataclasses import dataclass
import numpy as np
from scipy.interpolate import LinearNDInterpolator, NearestNDInterpolator, RegularGridInterpolator
from scipy.ndimage import binary_dilation, distance_transform_edt, median_filter
from scipy.spatial import QhullError


@dataclass
class SurfaceModels:
    nx: int
    ny: int
    grid_res: float
    x_min: float
    y_min: float
    gx: np.ndarray        # (nx,) local X coordinates
    gy: np.ndarray        # (ny,) local Y coordinates
    dtm: np.ndarray       # (ny, nx) float64
    dsm: np.ndarray       # (ny, nx) float64
    chm: np.ndarray       # (ny, nx) float64
    z_norm: np.ndarray    # (N,) float64 normalized height above DTM for each point
    dtm_min_shift: float  # residual minimum of DTM subtracted so min(dtm) == 0.0
    footprint_area_ha: float  # actual data footprint area (ha) excluding empty bounding corners


def _fill_nan_with_nearest(grid_2d: np.ndarray, valid_mask: np.ndarray) -> np.ndarray:
    """Fill NaN cells in a 2D array using nearest valid neighbor values."""
    if np.all(valid_mask):
        return grid_2d
    out = grid_2d.copy()
    _, nearest_idx = distance_transform_edt(~valid_mask, return_indices=True)
    out = out[tuple(nearest_idx)]
    return out


def build_dtm_dsm_chm(
    xyz_local: np.ndarray,
    classification: np.ndarray,
    grid_res: float = 0.5,
) -> SurfaceModels:
    """Interpolate DTM (TIN), pit-free DSM, CHM = max(0, DSM - DTM), and point z_norm."""
    x = xyz_local[:, 0]
    y = xyz_local[:, 1]
    z = xyz_local[:, 2]

    x_min = float(np.floor(x.min() / grid_res) * grid_res)
    y_min = float(np.floor(y.min() / grid_res) * grid_res)
    x_max = float(np.ceil(x.max() / grid_res) * grid_res)
    y_max = float(np.ceil(y.max() / grid_res) * grid_res)

    nx = max(4, int(round((x_max - x_min) / grid_res)) + 1)
    ny = max(4, int(round((y_max - y_min) / grid_res)) + 1)

    gx = x_min + np.arange(nx, dtype=np.float64) * grid_res
    gy = y_min + np.arange(ny, dtype=np.float64) * grid_res
    grid_x, grid_y = np.meshgrid(gx, gy)  # shape (ny, nx)

    # 1. DTM via Delaunay Linear TIN on ASPRS Class 2 ground points + Nearest edge fill
    ground_mask = classification == 2
    if int(np.sum(ground_mask)) < 4:
        low_thresh = float(np.percentile(z, 5.0))
        ground_mask = z <= low_thresh

    ground_pts = xyz_local[ground_mask]
    # Deduplicate near-identical ground XY coordinates by binning to 0.1m for robust TIN
    if len(ground_pts) > 50_000:
        rng = np.random.default_rng(42)
        idx = rng.choice(len(ground_pts), size=50_000, replace=False)
        ground_sample = ground_pts[idx]
    else:
        ground_sample = ground_pts

    try:
        lin_dtm = LinearNDInterpolator(ground_sample[:, :2], ground_sample[:, 2])
        dtm = lin_dtm(grid_x, grid_y)
    except (QhullError, ValueError):
        dtm = np.full_like(grid_x, np.nan, dtype=np.float64)

    nan_dtm = ~np.isfinite(dtm)
    if np.any(nan_dtm):
        near_dtm = NearestNDInterpolator(ground_sample[:, :2], ground_sample[:, 2])
        dtm[nan_dtm] = near_dtm(grid_x[nan_dtm], grid_y[nan_dtm])
    dtm = np.nan_to_num(dtm, nan=float(np.min(ground_sample[:, 2])))

    # Shift Z so minimum DTM sits cleanly at 0.0 in local 3D scene coordinates
    dtm_min_shift = float(np.min(dtm))
    dtm = dtm - dtm_min_shift
    z_shifted = z - dtm_min_shift
    xyz_local[:, 2] = z_shifted

    # 2. Pit-free DSM: maximum Z per cell -> TIN gap fill -> spike/pit suppression
    ix = np.clip(np.round((x - x_min) / grid_res).astype(np.int32), 0, nx - 1)
    iy = np.clip(np.round((y - y_min) / grid_res).astype(np.int32), 0, ny - 1)
    flat_idx = iy * nx + ix

    occupied = np.zeros(nx * ny, dtype=bool)
    occupied[flat_idx] = True
    footprint_mask = binary_dilation(
        occupied.reshape((ny, nx)),
        structure=np.ones((5, 5), dtype=bool),
    )
    footprint_area_ha = max(float(np.sum(footprint_mask) * (grid_res ** 2)) / 10_000.0, 1e-4)

    dsm_flat = np.full(nx * ny, -np.inf, dtype=np.float64)
    np.maximum.at(dsm_flat, flat_idx, z_shifted)
    dsm_raw = dsm_flat.reshape((ny, nx))
    valid_dsm = np.isfinite(dsm_raw)

    if np.sum(valid_dsm) >= 4:
        vy, vx = np.where(valid_dsm)
        pts_xy = np.column_stack((gx[vx], gy[vy]))
        pts_z = dsm_raw[vy, vx]
        try:
            lin_dsm = LinearNDInterpolator(pts_xy, pts_z)
            dsm = lin_dsm(grid_x, grid_y)
        except (QhullError, ValueError):
            dsm = np.full_like(grid_x, np.nan, dtype=np.float64)
        nan_dsm = ~np.isfinite(dsm)
        if np.any(nan_dsm):
            dsm[nan_dsm] = _fill_nan_with_nearest(
                np.where(valid_dsm, dsm_raw, 0.0), valid_dsm
            )[nan_dsm]
    else:
        dsm = _fill_nan_with_nearest(np.where(valid_dsm, dsm_raw, dtm), valid_dsm)

    # Pit-free suppression: fill isolated deep downward laser gaps inside canopy
    dsm_med = median_filter(dsm, size=3)
    pit_mask = (dsm_med - dsm) > 1.5
    dsm = np.where(pit_mask, dsm_med, dsm)
    dsm = np.maximum(dsm, dtm)
    dsm = np.nan_to_num(dsm, nan=0.0)

    # 3. CHM = max(0, DSM - DTM)
    chm = np.clip(dsm - dtm, 0.0, None)
    chm = np.nan_to_num(chm, nan=0.0)

    # 4. Normalize each point's height above the interpolated DTM
    dtm_interp = RegularGridInterpolator(
        (gy, gx), dtm, method="linear", bounds_error=False, fill_value=None
    )
    dtm_at_pts = dtm_interp(np.column_stack((y, x)))
    dtm_at_pts = np.nan_to_num(dtm_at_pts, nan=0.0)
    z_norm = np.clip(z_shifted - dtm_at_pts, 0.0, None)

    return SurfaceModels(
        nx=nx,
        ny=ny,
        grid_res=grid_res,
        x_min=x_min,
        y_min=y_min,
        gx=gx,
        gy=gy,
        dtm=dtm,
        dsm=dsm,
        chm=chm,
        z_norm=z_norm,
        dtm_min_shift=dtm_min_shift,
        footprint_area_ha=footprint_area_ha,
    )
