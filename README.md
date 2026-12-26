# Forest LiDAR GIS 3D — Ứng dụng GIS 3D trong Quản lý rừng & Ước tính Sinh khối

Hệ thống WebGIS 3D xử lý dữ liệu quét laser hàng không LiDAR (`.las` / `.laz`) từ đầu đến cuối:

1. **Point Cloud Processing:** Đọc tệp `.las`/`.laz` (`laspy[lazrs]`), khử nhiễu ngoại lai (SOR) và tự động phân loại điểm mặt đất ASPRS Class 2.
2. **Surface Models (TIN & Raster):** Nội suy mô hình độ cao mặt đất (**DTM**), mô hình bề mặt tán khử hố (**Pit-free DSM**) và mô hình chiều cao tán rừng (**CHM = DSM − DTM**), trực quan hóa 3D kèm đường đồng mức và mặt cắt dọc (*Cross-Section*).
3. **Individual Tree Segmentation & CityGML LOD0–LOD3:** Tách cá thể cây bằng thuật toán cửa sổ biến thiên `r(H) = max(1.2, 0.85 + 0.055 * H)` + **Watershed** và tái tạo 4 cấp độ chi tiết (`LOD0` ranh tán 2.5D, `LOD1` lăng trụ đùn, `LOD2` cây thực vật `@dgreenheck/ez-tree` mức trung bình, `LOD3` cây ez-tree chi tiết kèm vỏ tán `ConvexHull` từ cụm điểm LiDAR thật), trên nền địa hình có đế địa chất 3D và vòm trời.
4. **Biomass & Carbon Estimation:** Ước tính `DBH`, `AGB`, Carbon và `CO2e` theo phương trình *Jucker et al. (2017)* và *Chave et al. (2014)* ở cả cấp từng cây (ITD) và cấp ô lưới `10 m × 10 m` (ABA), xuất chuẩn `.tif`, `.geojson`, `.csv`.

## Kiến trúc Backend 3 tầng & Lưu trữ lai (File Store + tùy chọn PostGIS)

Từ phiên bản `2.0.0`, thư mục `backend/app/` được tách rõ 3 tầng (kèm nhân tính toán khoa học `pipeline/`):

- **Layer 1 — API (`app/api/routes.py`):** Định tuyến FastAPI (`/api/health`, `/api/datasets`, `/api/process`, `/api/upload`, `/api/exports/*`, `/api/runs`, `/api/trees/nearby`), chỉ gọi Service qua Dependency Injection (`app/dependencies.py`).
- **Layer 2 — Service (`app/services/`):** `DatasetService`, `ForestPipelineService`, `ExportService` điều phối nghiệp vụ, mã băm cache SHA-256, kiểm soát lỗi và đồng bộ PostGIS tùy chọn.
- **Layer 3 — Repository (`app/repositories/`):** `FileDatasetRepository` (`data/raw/`), `FileArtifactRepository` (`data/processed/{dataset_id}/{digest}/` gồm `bundle.json` + 6 tệp GIS `.tif/.geojson/.csv`), `PostGISRepository` (`psycopg3` + pool + `ST_DWithin` với lược đồ [backend/db/init_postgis.sql](backend/db/init_postgis.sql)), và `NullSpatialDatabaseRepository` (fallback tự động khi `DATABASE_URL` để trống).
- **Compute Kernel (`app/pipeline/`):** 6 mô-đun xử lý LiDAR thuần tính toán (`lidar_io.py`, `surface_models.py`, `tree_segmentation.py`, `lod_builder.py`, `biomass_estimator.py`, `gis_exporter.py`).

## Khởi chạy nhanh

### 1. Chế độ File Store (không cần PostgreSQL)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
```

### 2. Chế độ đầy đủ FastAPI + PostgreSQL/PostGIS (Docker Compose — local hoặc Azure VM)
```powershell
docker compose up --build
```
Xem cấu hình biến môi trường mẫu trong [backend/.env.example](backend/.env.example).

> **Lưu ý triển khai trên Azure:** Không nên gắn `PGDATA` của container `postgis/postgis` lên **Azure Files (SMB)** trong Azure Container Apps vì rủi ro lỗi khóa tệp POSIX/`fsync`. Khi triển khai có PostGIS bền vững trên đám mây, nên dùng **Azure Database for PostgreSQL Flexible Server** (hoặc **Neon/Supabase** miễn phí có bật `postgis`) trỏ qua biến `DATABASE_URL`, hoặc chạy `docker-compose.yml` trên **Azure VM** với Managed Disk `ext4`.

### 3. Frontend (React + Three.js + Vite)
```powershell
cd frontend
npm install
npm run dev
```
Truy cập ứng dụng tại `http://127.0.0.1:5173`.

### 4. Kiểm thử & Tài liệu kiểm định
```powershell
cd backend;  .\.venv\Scripts\pytest.exe tests\test_pipeline.py -v   # 14 test backend (gồm 3-layer + PostGIS WKT/DI)
cd frontend; npx tsc --noEmit; npm run build                        # Build TypeScript + Vite
cd frontend; npx playwright test --reporter=list                    # 18 test E2E (cần backend + frontend đang chạy)
```

Bộ hồ sơ tài liệu và minh chứng trong `docs/`:
- [Hồ sơ Kỹ thuật & Báo cáo QA tổng hợp](docs/TECHNICAL_SPEC_AND_QA_REPORT.md)
- [Tổng kết nâng cấp Phase 3 & ảnh minh chứng](docs/WALKTHROUGH_PHASE3.md)
- [Kế hoạch kiến trúc ban đầu (Phase 1)](docs/IMPLEMENTATION_PLAN.md)
- [Báo cáo Audit 9 lỗ hổng & Gia cố Edge-case (Phase 2)](docs/QA_HARDENING_PLAN.md)
- [Ảnh đề bài #15](docs/topic_15_requirement.png) · Thư mục 23 ảnh chụp kiểm định: [docs/qa_screenshots/](docs/qa_screenshots/)

## Triển khai giao diện trên Vercel & Backend trên Azure Docker + Supabase PostGIS

- **Frontend (Vercel):** Chọn `frontend` làm Root Directory, cấu hình `VITE_API_ORIGIN=https://forest-lidar-api.whitecoast-b60ef43a.malaysiawest.azurecontainerapps.io` (không có `/api`).
- **Backend (Azure Container Apps — Docker `:v2`):** Dùng [backend/Dockerfile](backend/Dockerfile) (Python 3.10 + `libexpat1`/`libgomp1` cho `rasterio`, copy `app/` và `db/`, tự làm ấm cache `MixedConifer`, mở cổng `8000`). Do gói *Azure for Students* chặn `az acr build` (`TasksOperationsNotAllowed`), image được build `linux/amd64` bằng **Podman trong WSL2** rồi đẩy lên Azure Container Registry (`forestlidaracrind`) và cập nhật Container App kèm secret `supabase-db-url` (`POSTGIS_POOL_MAX=2`).
- **Database (Supabase PostGIS 3.3.7 — Session pooler IPv4 cổng `5432`):** Lưu trữ bền vững 4 bảng (`datasets`, `processing_runs`, `forest_tree`, `biomass_grid_cell`) kèm chỉ mục GiST (`Polygon` LoD 0 và `PolyhedralSurfaceZ` LoD 3). Đặt `DATABASE_URL` trong `backend/.env` (đã chặn ở `.gitignore` & `.dockerignore`) khi chạy cục bộ.

## Nguồn dữ liệu & Giấy phép (License)

- **Dữ liệu LiDAR mẫu (`MixedConifer.laz`, `Megaplot.laz`):** Trích từ thư mục `inst/extdata/` của dự án mã nguồn mở [r-lidar/lidR](https://github.com/r-lidar/lidR) (tác giả: *Jean-Romain Roussel*, *David Auty*, *Florian De Boissieu* và cộng sự).
- **Giấy phép gói `r-lidar/lidR`:** **GNU General Public License v3.0 (`GPL-3`)**.
- **Lưu ý sử dụng:** Dự án này sử dụng hai tệp mẫu chỉ cho mục đích nghiên cứu, học tập và minh họa trong đồ án học phần IE402; khi phân phối lại cần giữ ghi công tác giả và điều khoản `GPL-3` tương ứng (nếu mở rộng thương mại mã nguồn đóng, nên thay bằng dữ liệu công cộng như USGS 3DEP).
- **Thư viện cây 3D `@dgreenheck/ez-tree`:** MIT License ([dgreenheck/ez-tree](https://github.com/dgreenheck/ez-tree)).
