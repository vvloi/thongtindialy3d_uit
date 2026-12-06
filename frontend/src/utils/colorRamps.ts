import * as THREE from "three";

export type RgbTuple = [number, number, number];

function lerpRgb(a: RgbTuple, b: RgbTuple, t: number): RgbTuple {
  const k = Math.max(0, Math.min(1, t));
  return [
    a[0] + (b[0] - a[0]) * k,
    a[1] + (b[1] - a[1]) * k,
    a[2] + (b[2] - a[2]) * k,
  ];
}

export function sampleStopRamp(stops: RgbTuple[], t: number): RgbTuple {
  const clamped = Math.max(0, Math.min(1, t));
  const scaled = clamped * (stops.length - 1);
  const idx = Math.min(stops.length - 2, Math.floor(scaled));
  return lerpRgb(stops[idx], stops[idx + 1], scaled - idx);
}

export const CHM_STOPS: RgbTuple[] = [
  [0.16, 0.19, 0.15], // forest litter / floor
  [0.09, 0.42, 0.36], // low shrub teal
  [0.16, 0.65, 0.35], // mid-canopy emerald
  [0.56, 0.82, 0.24], // upper canopy chartreuse
  [0.95, 0.82, 0.22], // emergent crown gold
];

export const ELEVATION_STOPS: RgbTuple[] = [
  [0.14, 0.28, 0.45],
  [0.15, 0.52, 0.50],
  [0.38, 0.70, 0.38],
  [0.82, 0.72, 0.36],
  [0.88, 0.48, 0.32],
];

export const TERRAIN_HYPSOMETRIC_STOPS: RgbTuple[] = [
  [0.16, 0.22, 0.15], // moist valley moss
  [0.23, 0.29, 0.18], // forest floor duff
  [0.34, 0.33, 0.22], // mid-slope loam
  [0.46, 0.41, 0.31], // dry ridge earth
  [0.56, 0.53, 0.48], // upper rocky crest
];

export const BIOMASS_STOPS: RgbTuple[] = [
  [0.11, 0.26, 0.32],
  [0.13, 0.52, 0.45],
  [0.48, 0.74, 0.32],
  [0.91, 0.68, 0.20],
  [0.85, 0.34, 0.18],
];

export function classificationToRgb(cls: number): RgbTuple {
  if (cls === 2) return [0.68, 0.48, 0.30]; // ASPRS 2: Ground
  if (cls === 3) return [0.48, 0.74, 0.28]; // ASPRS 3: Low Vegetation
  if (cls === 4) return [0.22, 0.72, 0.38]; // ASPRS 4: Medium Vegetation
  if (cls === 5) return [0.10, 0.64, 0.46]; // ASPRS 5: High Vegetation
  if (cls === 11) return [0.58, 0.63, 0.70]; // ASPRS 11: Road / Surface
  return [0.28, 0.72, 0.88]; // ASPRS 1 / Unclassified Canopy
}

const tempColor = new THREE.Color();

export function treeIdToRgb(treeId: number): RgbTuple {
  if (treeId <= 0) return [0.32, 0.36, 0.42];
  const hue = ((treeId * 137.508) % 360) / 360;
  tempColor.setHSL(hue, 0.72, 0.54);
  return [tempColor.r, tempColor.g, tempColor.b];
}

export function rgbToCss(rgb: RgbTuple): string {
  return `rgb(${Math.round(rgb[0] * 255)},${Math.round(rgb[1] * 255)},${Math.round(rgb[2] * 255)})`;
}
