"""Allometric biomass, Carbon, CO2e estimation (Individual Tree + 10m ABA Grid)."""

from __future__ import annotations

from dataclasses import dataclass
import numpy as np

from app.config import DEFAULT_ABA_CELL_SIZE_M
from app.schemas import BiomassGrid, BiomassGridCell, StandSummary
from app.pipeline.surface_models import SurfaceModels
from app.pipeline.tree_segmentation import SegmentedTree


@dataclass
class TreeBiomassResult:
    dbh_cm: float
    agb_kg: float
    carbon_kg: float
    co2e_kg: float


@dataclass
class ForestBiomassOutput:
    tree_metrics: dict[int, TreeBiomassResult]
    stand_summary: StandSummary
    biomass_grid: BiomassGrid


def estimate_forest_biomass(
    trees: list[SegmentedTree],
    surfaces: SurfaceModels,
    xyz_local: np.ndarray,
    biome: str = "conifer",
    wood_density: float = 0.45,
    aba_cell_size: float = DEFAULT_ABA_CELL_SIZE_M,
) -> ForestBiomassOutput:
    """Estimate individual-tree DBH/AGB/Carbon (Jucker 2017 / Chave 2014) and 10m ABA grid."""
    tree_metrics: dict[int, TreeBiomassResult] = {}

    heights: list[float] = []
    dbhs: list[float] = []
    agbs: list[float] = []
    basal_areas: list[float] = []

    for t in trees:
        h = max(0.5, t.height_m)
        cd = max(0.4, t.crown_diameter_m)
        # Jucker et al. (2017) DBH from LiDAR height & crown diameter
        dbh_cm = float(0.557 * ((h * cd) ** 0.809))
        dbh_cm = max(2.0, dbh_cm)

        if biome == "tropical":
            # Chave et al. (2014) pantropical moist/tropical allometric model
            agb_kg = float(0.0673 * ((wood_density * (dbh_cm ** 2) * h) ** 0.976))
        else:
            # Jucker et al. (2017) gymnosperm/conifer biomass model scaled by relative wood density
            agb_kg = float(0.109 * ((h * cd) ** 1.790) * (wood_density / 0.45))

        carbon_kg = float(0.47 * agb_kg)
        co2e_kg = float((44.0 / 12.0) * carbon_kg)

        tree_metrics[t.tree_id] = TreeBiomassResult(
            dbh_cm=round(dbh_cm, 2),
            agb_kg=round(agb_kg, 2),
            carbon_kg=round(carbon_kg, 2),
            co2e_kg=round(co2e_kg, 2),
        )

        heights.append(h)
        dbhs.append(dbh_cm)
        agbs.append(agb_kg)
        basal_areas.append(float(np.pi * ((dbh_cm / 200.0) ** 2)))  # m^2

    # Study area in hectares from actual occupied LiDAR footprint
    area_ha = max(surfaces.footprint_area_ha, 1e-4)

    tree_count = len(trees)
    total_agb_kg = float(sum(agbs))
    agb_ton_per_ha = float((total_agb_kg / 1000.0) / area_ha)
    total_carbon_ton = float((total_agb_kg * 0.47) / 1000.0)
    carbon_ton_per_ha = float(total_carbon_ton / area_ha)
    total_co2e_ton = float(total_carbon_ton * (44.0 / 12.0))

    mean_height_m = float(np.mean(heights)) if heights else 0.0
    max_height_m = float(np.max(heights)) if heights else 0.0
    sum_ba = float(sum(basal_areas))
    loreys_height_m = (
        float(sum(h * ba for h, ba in zip(heights, basal_areas)) / sum_ba)
        if sum_ba > 1e-9
        else mean_height_m
    )
    mean_dbh_cm = float(np.mean(dbhs)) if dbhs else 0.0
    canopy_cover_pct = float(100.0 * np.mean(surfaces.chm >= 2.0))

    # Area-Based Approach (ABA) 10m x 10m grid metrics
    x = xyz_local[:, 0]
    y = xyz_local[:, 1]
    z_norm = surfaces.z_norm

    x_min = float(surfaces.x_min)
    y_min = float(surfaces.y_min)
    x_span = float(surfaces.nx * surfaces.grid_res)
    y_span = float(surfaces.ny * surfaces.grid_res)
    aba_nx = max(1, int(np.ceil(x_span / aba_cell_size)))
    aba_ny = max(1, int(np.ceil(y_span / aba_cell_size)))

    pt_ix = np.clip(((x - x_min) / aba_cell_size).astype(np.int32), 0, aba_nx - 1)
    pt_iy = np.clip(((y - y_min) / aba_cell_size).astype(np.int32), 0, aba_ny - 1)

    tree_cell_counts = np.zeros((aba_ny, aba_nx), dtype=np.int32)
    for t in trees:
        tix = int(np.clip((t.x - x_min) / aba_cell_size, 0, aba_nx - 1))
        tiy = int(np.clip((t.y - y_min) / aba_cell_size, 0, aba_ny - 1))
        tree_cell_counts[tiy, tix] += 1

    cells: list[BiomassGridCell] = []
    aba_agb_values: list[float] = []

    for iy in range(aba_ny):
        for ix in range(aba_nx):
            in_cell = (pt_ix == ix) & (pt_iy == iy)
            if not np.any(in_cell):
                continue
            zn_cell = z_norm[in_cell]
            cc_frac = float(np.mean(zn_cell > 2.0))
            chm_p95 = float(np.percentile(zn_cell, 95)) if len(zn_cell) >= 3 else float(np.max(zn_cell))
            # Asner & Mascaro (2014) LiDAR canopy structure biomass density (Mg/ha)
            agb_cell_ton_ha = float(1.45 * cc_frac * (max(0.0, chm_p95) ** 1.65) * (wood_density / 0.50))
            aba_agb_values.append(agb_cell_ton_ha)

            cells.append(
                BiomassGridCell(
                    ix=ix,
                    iy=iy,
                    x_center=round(x_min + (ix + 0.5) * aba_cell_size, 2),
                    y_center=round(y_min + (iy + 0.5) * aba_cell_size, 2),
                    agb_ton_ha=round(agb_cell_ton_ha, 2),
                    chm_p95=round(chm_p95, 2),
                    canopy_cover_pct=round(cc_frac * 100.0, 1),
                    tree_count=int(tree_cell_counts[iy, ix]),
                )
            )

    aba_agb_ton_per_ha = float(np.mean(aba_agb_values)) if aba_agb_values else 0.0

    stand_summary = StandSummary(
        tree_count=tree_count,
        stem_density_per_ha=round(tree_count / area_ha, 1),
        mean_height_m=round(mean_height_m, 2),
        max_height_m=round(max_height_m, 2),
        loreys_height_m=round(loreys_height_m, 2),
        mean_dbh_cm=round(mean_dbh_cm, 2),
        canopy_cover_pct=round(canopy_cover_pct, 1),
        total_agb_kg=round(total_agb_kg, 2),
        agb_ton_per_ha=round(agb_ton_per_ha, 2),
        aba_agb_ton_per_ha=round(aba_agb_ton_per_ha, 2),
        total_carbon_ton=round(total_carbon_ton, 3),
        carbon_ton_per_ha=round(carbon_ton_per_ha, 2),
        total_co2e_ton=round(total_co2e_ton, 3),
    )

    biomass_grid = BiomassGrid(
        cell_size=aba_cell_size,
        nx=aba_nx,
        ny=aba_ny,
        x_min=round(x_min, 3),
        y_min=round(y_min, 3),
        cells=cells,
    )

    return ForestBiomassOutput(
        tree_metrics=tree_metrics,
        stand_summary=stand_summary,
        biomass_grid=biomass_grid,
    )
