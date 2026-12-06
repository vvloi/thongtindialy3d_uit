import type { DatasetInfo, ProcessRequest, SceneBundleResponse } from "../types/gis3d";

const API_BASE = `${(import.meta.env.VITE_API_ORIGIN || "").replace(/\/+$/, "")}/api`;

async function extractErrorDetail(res: Response): Promise<string> {
  const raw = await res.text();
  try {
    const parsed = JSON.parse(raw) as { detail?: string };
    if (parsed && typeof parsed.detail === "string") {
      return parsed.detail;
    }
  } catch {
    // non-JSON body
  }
  return raw || `HTTP ${res.status}`;
}

export async function fetchDatasets(): Promise<DatasetInfo[]> {
  const res = await fetch(`${API_BASE}/datasets`);
  if (!res.ok) {
    throw new Error(`Không tải được danh sách dữ liệu (${res.status})`);
  }
  return res.json();
}

export async function processDataset(
  req: ProcessRequest,
  signal?: AbortSignal
): Promise<SceneBundleResponse> {
  const res = await fetch(`${API_BASE}/process`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(req),
    signal,
  });
  if (!res.ok) {
    const detail = await extractErrorDetail(res);
    throw new Error(`Lỗi xử lý LiDAR (${res.status}): ${detail}`);
  }
  return res.json();
}

export async function uploadLidarFile(file: File): Promise<DatasetInfo> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${API_BASE}/upload`, {
    method: "POST",
    body: form,
  });
  if (!res.ok) {
    const detail = await extractErrorDetail(res);
    throw new Error(`Tải lên thất bại (${res.status}): ${detail}`);
  }
  return res.json();
}

export function getExportDownloadUrl(datasetId: string, exportRelPath: string): string {
  const cleanPath = exportRelPath
    .split("/")
    .filter(Boolean)
    .map(encodeURIComponent)
    .join("/");
  return `${API_BASE}/exports/${encodeURIComponent(datasetId)}/${cleanPath}`;
}
