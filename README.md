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

Chọn thư mục `frontend` làm Root Directory của dự án Vercel. Cấu hình biến môi trường build `VITE_API_ORIGIN` bằng địa chỉ gốc HTTPS của backend FastAPI (ví dụ `https://api.example.com`, không có `/api`), rồi triển khai lại. Khi không đặt biến này, giao diện gọi `/api` trên cùng origin; Vite chuyển tiếp các yêu cầu đó tới backend cục bộ trong chế độ phát triển.

Backend cần được chạy trên một dịch vụ hỗ trợ xử lý Python và lưu tệp bền vững. Backend hiện ghi dữ liệu tải lên và kết quả xử lý vào hệ thống tệp, nhận tệp tới 200 MB và có thể trả kết quả lớn hơn giới hạn payload mặc định của Vercel Functions, nên không thể triển khai nguyên trạng như một Function mà vẫn giữ đầy đủ chức năng.

Trên máy chủ backend, có thể đặt `LIDAR_DATA_DIR` tới thư mục lưu trữ bền vững có quyền ghi. Ứng dụng tạo các thư mục `raw` và `processed` tại đó và sao chép dữ liệu mẫu khi cần; các tệp đã tồn tại không bị ghi đè.
