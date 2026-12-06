# Forest LiDAR GIS 3D — Ứng dụng GIS 3D trong Quản lý rừng & Ước tính Sinh khối

Hệ thống WebGIS 3D xử lý dữ liệu quét laser hàng không LiDAR (`.las` / `.laz`) từ đầu đến cuối:

1. **Point Cloud Processing:** Đọc tệp `.las`/`.laz` (`laspy[lazrs]`), khử nhiễu ngoại lai (SOR) và tự động phân loại điểm mặt đất ASPRS Class 2.
2. **Surface Models (TIN & Raster):** Nội suy mô hình độ cao mặt đất (**DTM**), mô hình bề mặt tán khử hố (**Pit-free DSM**) và mô hình chiều cao tán rừng (**CHM = DSM − DTM**), trực quan hóa 3D kèm đường đồng mức và mặt cắt dọc (*Cross-Section*).
3. **Individual Tree Segmentation & CityGML LOD0–LOD3:** Tách cá thể cây bằng thuật toán cửa sổ biến thiên + **Watershed** và tái tạo 4 cấp độ chi tiết (`LOD0` ranh tán 2.5D, `LOD1` lăng trụ đùn, `LOD2` cây thực vật `@dgreenheck/ez-tree` mức trung bình, `LOD3` cây ez-tree chi tiết kèm vỏ tán `ConvexHull` từ cụm điểm LiDAR thật), trên nền địa hình có đế địa chất 3D và vòm trời.
4. **Biomass & Carbon Estimation:** Ước tính $\text{DBH}$, $\text{AGB}$, Carbon và $\text{CO}_2\text{e}$ theo phương trình *Jucker et al. (2017)* và *Chave et al. (2014)* ở cả cấp từng cây và cấp ô lưới $10\text{ m} \times 10\text{ m}$ (ABA), xuất chuẩn `.tif`, `.geojson`, `.csv`.

## Khởi chạy nhanh

### 1. Backend (FastAPI + Python 3.10)
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\uvicorn.exe app.main:app --host 127.0.0.1 --port 8000
```

### 2. Frontend (React + Three.js + Vite)
```powershell
cd frontend
npm install
npm run dev
```
Truy cập ứng dụng tại `http://127.0.0.1:5173`.

### 3. Kiểm thử & Tài liệu kiểm định (dành cho đồng đội verify)
```powershell
cd backend;  .\.venv\Scripts\pytest.exe tests\test_pipeline.py -v   # 12 test backend + edge cases
cd frontend; npx tsc --noEmit; npm run build                        # Build TypeScript + Vite
cd frontend; npx playwright test --reporter=list                    # 18 test E2E (cần backend + frontend đang chạy)
```

Bộ hồ sơ tài liệu và minh chứng trong `docs/`:
- [Hồ sơ Kỹ thuật & Báo cáo QA tổng hợp](docs/TECHNICAL_SPEC_AND_QA_REPORT.md)
- [Tổng kết nâng cấp Phase 3 & ảnh minh chứng](docs/WALKTHROUGH_PHASE3.md)
- [Kế hoạch kiến trúc ban đầu (Phase 1)](docs/IMPLEMENTATION_PLAN.md)
- [Báo cáo Audit 9 lỗ hổng & Gia cố Edge-case (Phase 2)](docs/QA_HARDENING_PLAN.md)
- [Ảnh đề bài #15](docs/topic_15_requirement.png) · Thư mục 23 ảnh chụp kiểm định: [docs/qa_screenshots/](docs/qa_screenshots/)

### Triển khai giao diện trên Vercel

Chọn thư mục `frontend` làm Root Directory của dự án Vercel. Cấu hình biến môi trường build `VITE_API_ORIGIN` bằng URL HTTPS của backend FastAPI (ví dụ `https://forest-lidar-api.whitecoast-b60ef43a.malaysiawest.azurecontainerapps.io`, không có `/api`), rồi triển khai lại. Khi không đặt biến này, giao diện gọi `/api` trên cùng origin; Vite chuyển tiếp các yêu cầu đó tới backend cục bộ trong chế độ phát triển.

Backend đi kèm sẵn [backend/Dockerfile](backend/Dockerfile) (Python 3.10 + `libexpat1`/`libgomp1` cho `rasterio`, tự làm ấm cache `MixedConifer`, mở cổng `8000`) để chạy trên **Azure Container Apps** hoặc bất kỳ nền tảng Docker/VPS nào hỗ trợ lưu tệp bền vững. Backend hiện ghi dữ liệu tải lên và kết quả xử lý vào hệ thống tệp, nhận tệp tới 200 MB và trả payload JSON ~3.5–10 MB nên không thể triển khai nguyên trạng như một Vercel Serverless Function.

Trên máy chủ backend, có thể đặt `LIDAR_DATA_DIR` tới thư mục lưu trữ bền vững có quyền ghi. Ứng dụng tạo các thư mục `raw` và `processed` tại đó và sao chép dữ liệu mẫu khi cần; các tệp đã tồn tại không bị ghi đè.
