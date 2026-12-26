# Forest LiDAR GIS 3D — Ứng dụng GIS 3D trong Quản lý rừng & Ước tính Sinh khối

Hệ thống WebGIS 3D xử lý dữ liệu quét laser hàng không LiDAR (`.las` / `.laz`) từ đầu đến cuối:

1. **Point Cloud Processing:** Giải nén `.las`/`.laz` trong bộ nhớ (`laspy[lazrs]`), khử nhiễu ngoại lai (SOR) và tự động phân loại điểm mặt đất ASPRS Class 2.
2. **Surface Models (TIN & Raster):** Nội suy **DTM**, **Pit-free DSM** và **CHM = DSM − DTM**, trực quan hóa 3D kèm đường đồng mức và mặt cắt dọc (*Cross-Section*).
3. **Individual Tree Segmentation & CityGML LOD0–LOD3:** Tách cá thể cây bằng cửa sổ biến thiên `r(H) = max(1.2, 0.85 + 0.055 * H)` + **Watershed** và tái tạo 4 cấp độ chi tiết (`LOD0` ranh tán 2.5D, `LOD1` lăng trụ đùn, `LOD2` cây `@dgreenheck/ez-tree` mức vừa, `LOD3` cây chi tiết kèm vỏ tán `ConvexHull` từ cụm điểm LiDAR thật).
4. **Biomass & Carbon Estimation:** Ước tính `DBH`, `AGB`, Carbon và `CO2e` theo *Jucker et al. (2017)* và *Chave et al. (2014)* ở cả cấp từng cây (ITD) và ô lưới `10 m × 10 m` (ABA), xuất chuẩn `.tif`, `.geojson`, `.csv` trực tiếp từ bộ nhớ (`rasterio.io.MemoryFile`).

## Kiến trúc Backend 3 tầng — 100% PostgreSQL/PostGIS (`v3.0.0`)

Từ phiên bản `3.0.0`, backend đã **bỏ hoàn toàn runtime file store** (`data/processed/`, `LIDAR_DATA_DIR`, `file_dataset_repo.py`, `file_artifact_repo.py`, `null_spatial_db_repo.py`); toàn bộ dữ liệu đi qua duy nhất **PostgreSQL/PostGIS**:

- **Layer 1 — API (`app/api/routes.py`):** `/api/health`, `/api/datasets`, `/api/process`, `/api/upload`, `/api/exports/{dataset_id}/{digest}/{filename}`, `/api/runs`, `/api/trees/nearby` (đều gọi Service qua `app/dependencies.py`).
- **Layer 2 — Service (`app/services/`):** `DatasetService` (xác thực header `.las/.laz` ≤ 50 MB trong RAM), `ForestPipelineService` (chạy pipeline trong RAM, cache `bundle_gz` nén gzip), `ExportService` (allowlist 6 tệp GIS, trả trực tiếp từ `BYTEA`).
- **Layer 3 — Repository (`app/repositories/`):** `ForestDatabaseRepository` & `PostGISRepository` (`psycopg3` + pool) quản lý 5 bảng trong [backend/db/init_postgis.sql](backend/db/init_postgis.sql): `datasets` (`raw_bytes`), `processing_runs` (`bundle_gz`), `forest_tree` (`Polygon` LoD 0 + `PolyhedralSurfaceZ` LoD 3 + GiST), `biomass_grid_cell` (`Polygon` ABA + GiST), và `export_artifacts` (6 tệp `.tif/.geojson/.csv`).
- **Compute Kernel (`app/pipeline/`):** 6 mô-đun tính toán khoa học thuần túy trong bộ nhớ (`lidar_io.py`, `surface_models.py`, `tree_segmentation.py`, `lod_builder.py`, `biomass_estimator.py`, `gis_exporter.py`).

## Khởi chạy nhanh

### 1. Chế độ đầy đủ FastAPI + PostgreSQL/PostGIS (Docker Compose — local hoặc Azure VM)
```powershell
docker compose up --build
```

### 2. Chạy Backend cục bộ nối Supabase PostgreSQL/PostGIS
Tạo `backend/.env` theo [backend/.env.example](backend/.env.example) (dùng Session pooler IPv4 cổng `5432`, URL-encode ký tự đặc biệt trong mật khẩu như `@` → `%40`):
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
```

### 3. Frontend (React + Three.js + Vite)
```powershell
cd frontend
npm install
npm run dev
```

### 4. Kiểm thử
```powershell
cd backend;  .\.venv\Scripts\pytest.exe tests\test_pipeline.py -v   # 14 test backend (InMemoryForestDBRepository)
cd frontend; npx tsc --noEmit; npm run build                        # Build TypeScript + Vite
cd frontend; npx playwright test --reporter=list                    # 18 test E2E (cần backend + frontend đang chạy)
```

## Triển khai Vercel + Azure Container Apps (`:v3`) + Supabase PostGIS

- **Frontend (Vercel):** `frontend/` với `VITE_API_ORIGIN=https://forest-lidar-api.whitecoast-b60ef43a.malaysiawest.azurecontainerapps.io`.
- **Backend (Azure Container Apps — Docker `:v3`):** dùng [backend/Dockerfile](backend/Dockerfile) (build `linux/amd64` bằng **Podman trong WSL2** vì *Azure for Students* chặn `az acr build`), push lên ACR `forestlidaracrind`, gắn `DATABASE_URL=secretref:supabase-db-url` và `POSTGIS_POOL_MAX=2`. Thư mục `data/raw/` chỉ là seed fixtures đọc-một-lần khi bảng `datasets` trống.
- **Database (Supabase PostGIS `3.3.7`):** lưu trữ bền vững toàn bộ dữ liệu gốc, cache nén `bundle_gz`, 6 tệp GIS và hình học không gian 2D/3D kèm chỉ mục GiST.

## Nguồn dữ liệu & Giấy phép (License)

- **Dữ liệu LiDAR mẫu (`MixedConifer.laz`, `Megaplot.laz`):** trích từ `inst/extdata/` của [r-lidar/lidR](https://github.com/r-lidar/lidR) (tác giả: *Jean-Romain Roussel*, *David Auty*, *Florian De Boissieu* và cộng sự), phát hành theo giấy phép **GNU General Public License v3.0 (`GPL-3`)**.
- **Thư viện cây 3D `@dgreenheck/ez-tree`:** MIT License ([dgreenheck/ez-tree](https://github.com/dgreenheck/ez-tree)).
