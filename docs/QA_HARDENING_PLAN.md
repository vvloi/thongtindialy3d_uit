> [!NOTE]
> **Báo cáo Audit & Gia cố (Phase 2):** Áp dụng ngay trước Phase 3 Enhancement. Xem kết quả hợp nhất mới nhất (12 pytest + 18 Playwright E2E) tại [TECHNICAL_SPEC_AND_QA_REPORT.md](./TECHNICAL_SPEC_AND_QA_REPORT.md).

# Kế Hoạch Double-Check Kỹ Thuật, Gia Cố Edge-Case & Nghiệm Thu Playwright Toàn Diện

## 1. Mục Tiêu & Bối Cảnh (Goal Description)

Sau khi rà soát độc lập từng dòng mã nguồn Backend, nhân đồ họa 3D Three.js, giao diện React, bộ kiểm thử `pytest` / Playwright và các artifact từ phiên chạy trước của Hydrogen, bản kế hoạch này giải quyết trọn vẹn **3 mục tiêu**:

1. **Chuyển đổi & Độc lập hóa Workspace sang `D:\sources\forest-lidar-gis3d`:** Dừng các tiến trình nền ở thư mục tạm cũ (`scratch`), di chuyển mã nguồn + dữ liệu mẫu sang `D:\sources\forest-lidar-gis3d` và khởi tạo sạch `.venv` cùng `node_modules` bản địa (tránh lỗi đường dẫn tuyệt đối cứng trong `.venv\Scripts\*.exe` trên Windows).
2. **Khắc phục triệt để 9 lỗ hổng kỹ thuật & Edge-Case thực tế phát hiện qua Audit:** Bao gồm lỗi ghi đè tệp xuất GIS khi trúng cache, sập `QhullError` trên địa hình suy biến, upload file `.laz` giả mạo/rỗng, sai lệch diện tích `area_ha` khi dải bay LiDAR nằm chéo, đua bất đồng bộ (*race condition*) khi chuyển dataset nhanh, và lỗi `Raycaster` bắt nhầm cây đã bị cắt ẩn bởi mặt phẳng *Cross-Section*.
3. **Nâng cấp Nghiệm thu Tự động (Backend Edge-Case `pytest` + Playwright E2E 14 Test Cases):** Mở rộng kiểm thử Playwright từ kịch bản cơ bản lên **14 kịch bản chuyên sâu** (kiểm chứng pixel thực trên WebGL Canvas, click chọn cây trực tiếp trên không gian 3D, click điều hướng trên bản đồ 2D, upload file `.laz` thật & chặn file hỏng ngay trên UI, kiểm tra đối chiếu số liệu xuất `.geojson`/`.csv` khớp KPI, cực trị tham số `0` cây, chuyển đổi nhanh liên tiếp) kèm ảnh chụp xác nhận từng test case.

> [!IMPORTANT]
> **Xác nhận trước khi chuyển sang Hydrogen thực thi:**
> - Thư mục `D:\sources\forest-lidar-gis3d` hiện đang trống và sẵn sàng. Kế hoạch sẽ thiết lập toàn bộ dự án độc lập tại đây (kèm thư mục `D:\sources\forest-lidar-gis3d\docs\` chứa báo cáo đặc tả code & ảnh chụp QA).
> - Sau khi kế hoạch hoàn tất, bạn hãy mở `D:\sources\forest-lidar-gis3d` làm **Active Workspace** chính thức trong Antigravity.

---

## 2. Báo Cáo Kết Quả Audit Mã Nguồn Của Hydrogen (9 Phát Hiện Thực Tế)

Bảng dưới đây tổng hợp chính xác các lỗi tiềm ẩn và lỗ hổng edge-case đã tìm thấy trực tiếp trong mã nguồn hiện tại:

| Mã lỗi | Mức độ | Vị trí tệp & Dòng | Mô tả lỗi kỹ thuật / Edge-Case thực tế | Giải pháp gia cố bắt buộc |
| :---: | :---: | :--- | :--- | :--- |
| **AUD-01** | **Cao** | `orchestrator.py` (L103–108, L175) | **Lỗi lệch dữ liệu xuất GIS khi trúng Cache:** JSON được cache theo mã băm `bundle_{digest}.json`, nhưng 6 tệp xuất (`chm.tif`, `trees_lod0.geojson`, `forest_inventory.csv`...) lại ghi đè chung vào một thư mục `processed/{dataset_id}/`. Khi đổi từ `conifer` sang `tropical` rồi quay lại `conifer` (trúng cache), tải file `.csv`/`.geojson` sẽ nhận nhầm số liệu của `tropical`! | Lưu tệp xuất GIS tách biệt theo thư mục con `processed/{dataset_id}/{digest}/` và phục vụ qua URL `/api/exports/{dataset_id}/{digest}/{filename}` để số liệu tải về khớp 100% với cảnh đang xem. |
| **AUD-02** | **Cao** | `main.py` (L51–75) | **Lỗ hổng Upload file `.las/.laz` hỏng hoặc giả mạo:** API `/api/upload` chỉ kiểm tra đuôi tên file rồi ghi thẳng vào `data/raw/`. Nếu người dùng tải lên file rỗng hoặc file văn bản đổi đuôi `.laz`, dataset hỏng sẽ lưu vĩnh viễn vào danh mục và gây lỗi `500` khi chọn. | Đọc kiểm tra header ngay trên file tạm bằng `laspy.open()` (xác nhận định dạng LAS/LAZ hợp lệ, `point_count >= 10`, kích thước $\le 200\text{ MB}$); nếu không hợp lệ thì xóa ngay file tạm và trả `HTTP 400` chi tiết. |
| **AUD-03** | **Cao** | `lidar_io.py` (L121–147) & `surface_models.py` (L74, L102) | **Crash `ValueError` / `QhullError` trên đám mây điểm suy biến:** Nếu sau lọc nhiễu còn $< 4$ điểm hoặc tất cả điểm mặt đất nằm thẳng hàng (dải quét hẹp 1D / hoàn toàn đồng phẳng XY), `xyz.min()` hoặc `LinearNDInterpolator` sẽ ném ngoại lệ làm sập server `500`. | Kiểm tra tối thiểu $\ge 4$ điểm hợp lệ (nếu thiếu trả lỗi `ValueError` được ánh xạ sang `HTTP 422/400`), đồng thời bọc `try ... except QhullError` quanh `LinearNDInterpolator` để tự động chuyển sang `NearestNDInterpolator`. |
| **AUD-04** | **Trung bình** | `biomass_estimator.py` (L75) & `orchestrator.py` (L205) | **Sai lệch diện tích rừng `area_ha` khi dải quét nằm nghiêng:** Công thức `nx * ny * grid_res^2` tính toàn bộ khung chữ nhật bao ngoài (kể cả góc trống không có điểm LiDAR), làm mật độ `cây/ha` và `tấn/ha` bị giảm giả tạo trên các lô rừng hình đa giác bất kỳ. | Tính diện tích thực của vùng có dữ liệu (`footprint_area_m2`) bằng phép giãn nở hình thái học (`binary_dilation`) trên mặt nạ các ô có điểm LiDAR (với fallback diện tích bao lồi 2D XY), giúp `area_ha` chuẩn xác cho mọi hình dáng lô rừng. |
| **AUD-05** | **Trung bình** | `tree_segmentation.py` (L83–89) | **Nguy cơ đa giác tán `LOD0` tự cắt (*Self-intersection*):** Khi số đỉnh $> 12$, việc lấy mẫu đều theo chỉ số `np.linspace` trên đường viền lõm có thể tạo cạnh cắt nhau, gây lỗi tam giác hóa trong `ExtrudeGeometry` của Three.js. | Sau khi rút gọn đỉnh, kiểm tra `Polygon(coords).is_valid`; nếu tự cắt thì lấy `poly.convex_hull` đơn giản hóa để đảm bảo 100% đa giác lồi/đơn hợp lệ và ngược chiều kim đồng hồ. |
| **AUD-06** | **Thấp** | `main.py` (L84) | **Kiểm tra Path Traversal bằng chuỗi:** Dùng `str(target).startswith(str(base_dir))` dễ bị vượt qua bởi thư mục anh em cùng tiền tố (`processed_backup`). | Thay bằng phương thức chuẩn `target.is_relative_to(base_dir)` của `pathlib.Path`. |
| **AUD-07** | **Cao** | `App.tsx` (L81–106) | **Đua bất đồng bộ (*Race Condition*) khi đổi Dataset nhanh:** Không có `AbortController` hay số thứ tự request; nếu chọn `Megaplot` (nặng) rồi chuyển ngay về `MixedConifer` (nhẹ), kết quả `Megaplot` trả về muộn sẽ ghi đè sai cảnh đang chọn. | Bổ sung `AbortController` vào `processDataset(req, signal)` và bộ đếm `activeRequestIdRef` trong `App.tsx` để hủy và bỏ qua hoàn toàn mọi phản hồi đến muộn. |
| **AUD-08** | **Trung bình** | `ForestSceneManager.ts` (L295, L322) | **Raycaster bắt nhầm đối tượng đã bị cắt ẩn bởi *Cross-Section*:** `THREE.Raycaster` không tự động loại trừ phần hình học nằm ngoài `clippingPlane`, dẫn tới click vào vùng trống đã cắt vẫn hiện thẻ cây "vô hình". | Lọc danh sách `hits` của `raycaster` với điều kiện `clippingPlane.distanceToPoint(hit.point) >= -1e-4` cho cả sự kiện rê chuột (`hoverLocal`) và click chọn cây. |
| **AUD-09** | **Trung bình** | `ControlPanel.tsx`, `BiomassDashboard.tsx`, `PointCloudLayer.ts` | **Xử lý trường hợp biên `0` cây tách được & Tái sử dụng Texture:** Khi đặt `min_tree_height` rất cao (ví dụ `15 m` trên rừng thấp) khiến `trees.length === 0`, bảng Top cây và biểu đồ trống chưa có thông báo trạng thái rỗng rõ ràng; `PointCloudLayer` đang tạo mới `CanvasTexture` mỗi lần nạp. | Hiển thị trạng thái rỗng thân thiện khi `tree_count === 0`, bảo vệ mọi phép chia/max khi danh sách cây rỗng, và khởi tạo `pointTexture` một lần duy nhất. |

---

## 3. Kiến Trúc Kiểm Định & Các Thay Đổi Dự Kiến (Proposed Changes)

```mermaid
flowchart TD
    P1["Phase 1: Dừng daemon cũ & Thiết lập Workspace độc lập tại D:/sources/forest-lidar-gis3d"] --> P2["Phase 2: Gia cố Backend (AUD-01..AUD-06) + Bộ Pytest Edge-Cases (12+ tests)"]
    P2 --> P3["Phase 3: Gia cố Frontend & Three.js (AUD-07..AUD-09) + Build sạch TypeScript"]
    P3 --> P4["Phase 4: Chạy Nghiệm thu Playwright E2E chuyên sâu (14 Test Cases + Kiểm tra Pixel WebGL)"]
    P4 --> P5["Phase 5: Xuất Báo cáo Kỹ thuật & QA vào docs/ + Cập nhật walkthrough.md"]
```

---

### Phân hệ 1: Di Chuyển & Chuẩn Hóa Workspace (`D:\sources\forest-lidar-gis3d`)

- Sao chép toàn bộ mã nguồn sạch (`README.md`, `backend/app`, `backend/scripts`, `backend/tests`, `backend/requirements.txt`, `backend/pytest.ini`, `backend/data/raw/*.laz`, `frontend/src`, `frontend/e2e`, `frontend/index.html`, `frontend/package.json`, `frontend/tsconfig.json`, `frontend/vite.config.ts`, `frontend/playwright.config.ts`) sang `D:\sources\forest-lidar-gis3d`.
- **Không** sao chép `.venv`, `node_modules`, `dist`, `test-results`, hay `data/processed` cũ; tạo mới môi trường ảo Python `D:\sources\forest-lidar-gis3d\backend\.venv` và cài đặt `npm install` trực tiếp tại `D:\sources\forest-lidar-gis3d\frontend`.

---

### Phân hệ 2: Gia Cố Backend & Xử Lý Edge-Cases (`backend/app/`)

#### [MODIFY] lidar_io.py
- Thêm lớp ngoại lệ nghiệp vụ `InvalidLidarDataError(ValueError)` khi file không đọc được hoặc có $< 10$ điểm hữu hạn hợp lệ.
- Xử lý an toàn trường hợp toàn bộ cường độ phản xạ bằng nhau (`p_high == p_low`) hoặc tất cả điểm có cùng độ cao.

#### [MODIFY] surface_models.py
- Bọc `LinearNDInterpolator` cho cả `DTM` và `DSM` bằng `try ... except (QhullError, ValueError)` để tự động chuyển sang `NearestNDInterpolator` khi điểm mặt đất thẳng hàng hoặc suy biến phẳng.
- Tính thêm `valid_footprint_m2`: dùng `scipy.ndimage.binary_dilation` (bán kính `2` ô lưới) trên mặt nạ các ô thực sự chứa điểm LiDAR để xác định diện tích thực của khu vực quét (`footprint_area_ha`), lưu vào `SurfaceModels`.

#### [MODIFY] tree_segmentation.py
- Trong `_extract_crown_polygon_from_patch`: sau khi giảm số đỉnh xuống $\le 12$, kiểm tra lại `Polygon(coords).is_valid and Polygon(coords).area > 0.05`; nếu vi phạm thì dùng `poly.convex_hull` rút gọn để không bao giờ sinh ra đa giác tự cắt.

#### [MODIFY] biomass_estimator.py & orchestrator.py & gis_exporter.py
- Sử dụng `surfaces.footprint_area_ha` thay cho diện tích khung chữ nhật bao ngoài khi tính `area_ha`, `stem_density_per_ha`, `agb_ton_per_ha` và `carbon_ton_per_ha`.
- Sửa **AUD-01**: hàm `_compute_cache_digest(...)` sinh mã băm 16 ký tự `digest`; lưu cả `bundle.json` lẫn 6 tệp xuất GIS (`dtm.tif`, `dsm.tif`, `chm.tif`, `trees_lod0.geojson`, `biomass_grid.geojson`, `forest_inventory.csv`) vào thư mục `PROCESSED_DATA_DIR / dataset_id / digest /`.
- Trường `exports` trả đường dẫn tương đối chứa `digest`: ví dụ `f"{digest}/dtm.tif"`, `f"{digest}/trees_lod0.geojson"`, v.v.

#### [MODIFY] main.py
- Bắt `InvalidLidarDataError` trả `HTTP 400` rõ ràng.
- Gia cố `POST /api/upload`:
  - Đọc ghi theo luồng (chunk `1 MB`), từ chối ngay với `HTTP 413` nếu vượt quá `200 MB` hoặc `HTTP 400` nếu tệp `0 byte`.
  - Ghi vào tệp tạm `.tmp`, mở kiểm tra bằng `laspy.open()` xác nhận đọc được header và `header.point_count >= 10` trước khi đổi tên chính thức sang `RAW_DATA_DIR`. Nếu lỗi, xóa tệp tạm ngay lập tức và trả `HTTP 400`.
- Cập nhật route tải file xuất hỗ trợ thư mục `digest`:
  ```python
  @app.get("/api/exports/{dataset_id}/{digest}/{filename}")
  def download_export(dataset_id: str, digest: str, filename: str) -> FileResponse:
      base_dir = PROCESSED_DATA_DIR.resolve()
      target = (base_dir / Path(dataset_id).name / Path(digest).name / Path(filename).name).resolve()
      if not target.is_relative_to(base_dir) or not target.exists():
          raise HTTPException(status_code=404, detail="Export file not found")
      ...
  ```

---

### Phân hệ 3: Gia Cố Frontend React & Nhân Đồ Họa Three.js (`frontend/src/`)

#### [MODIFY] api.ts & BiomassDashboard.tsx
- Thêm tham số `signal?: AbortSignal` vào `processDataset(req, signal)`.
- Cập nhật `getExportDownloadUrl(datasetId, exportRelPath)` nối trực tiếp chuỗi `exportRelPath` (`{digest}/{filename}`) mà không encode dấu `/` ngăn cách giữa `digest` và `filename`:
  ```typescript
  export function getExportDownloadUrl(datasetId: string, exportRelPath: string): string {
    const cleanPath = exportRelPath.split("/").map(encodeURIComponent).join("/");
    return `${API_BASE}/exports/${encodeURIComponent(datasetId)}/${cleanPath}`;
  }
  ```
- Trong `BiomassDashboard.tsx`: hiển thị thông báo rõ ràng khi `trees.length === 0` (*"Không có cây nào vượt ngưỡng chiều cao tối thiểu hiện tại"*).

#### [MODIFY] App.tsx
- Thêm `abortControllerRef` và `requestSeqRef` trong `runProcess`: hủy request đang chạy nếu người dùng kích hoạt lượt xử lý mới, bỏ qua lỗi `AbortError`, và chỉ tắt `loading` khi `seq === requestSeqRef.current`.
- Dùng `layerStateRef` giữ trạng thái hiển thị mới nhất để `runProcess` không bị phụ thuộc vòng lặp closure.

#### [MODIFY] ForestSceneManager.ts & PointCloudLayer.ts
- Trong `ForestSceneManager.ts`: thêm hàm kiểm tra điểm giao cắt nằm trong miền hiển thị của mặt phẳng cắt dọc:
  ```typescript
  private isPointVisibleByClip(p: THREE.Vector3): boolean {
    return this.clippingPlane.distanceToPoint(p) >= -1e-4;
  }
  ```
  Áp dụng lọc trên mọi kết quả `raycaster.intersectObjects` ở cả `handlePointerMove` và `handlePointerUp`, đồng thời thêm phương thức công khai `getCanvasPixelStats()` (hoặc hỗ trợ đọc pixel WebGL trực tiếp từ bài test) và đảm bảo khi cây đang chọn bị cắt khuất hoặc đổi dataset thì thẻ chọn được cập nhật hợp lý.
- Trong `PointCloudLayer.ts`: khởi tạo `pointTexture` một lần duy nhất trong constructor và chỉ hủy trong `destroy()` cuối vòng đời của SceneManager.

---

### Phân hệ 4: Mở Rộng Bộ Kiểm Thử Edge-Case (`pytest` & `Playwright`)

#### [MODIFY] backend/tests/test_pipeline.py
Mở rộng lên **12 bài kiểm thử tự động** bao phủ toàn bộ trường hợp biên:
1. Kiểm tra đọc dữ liệu mẫu `MixedConifer.laz` & `Megaplot.laz`.
2. Ràng buộc vật lý `CHM >= 0`, `DSM >= DTM`, không có `NaN`/`Inf`.
3. Thứ tự tam giác nghiêm ngặt `LOD0 < LOD1 < LOD2 < LOD3` và tính hợp lệ hình học (`Polygon.is_valid`) của toàn bộ đa giác `LOD0`.
4. Kiểm tra chế độ `tropical` (*Chave 2014*) vs `conifer` (*Jucker 2017*).
5. **Edge-case Cache & Export Isolation (AUD-01):** Chạy `mixed_conifer` với `conifer`, sau đó chạy với `tropical`, rồi chạy lại `conifer` (cache hit) → kiểm tra cả hai đường dẫn xuất CSV/GeoJSON của `conifer` và `tropical` tồn tại độc lập và chứa đúng giá trị `agb_kg` riêng của từng chế độ!
6. **Edge-case Upload file giả mạo / rỗng (AUD-02):** Upload file rỗng `0 byte`, file đuôi `.txt`, và file `.laz` giả chứa nội dung rác `"NOT_A_LAS_FILE"` → tất cả đều trả `HTTP 400` và **không** xuất hiện trong `GET /api/datasets`.
7. **Edge-case Đám mây điểm không có phân loại mặt đất (`Class == 0` toàn bộ):** Tạo file `.las` tổng hợp không có Class 2 → xác nhận `ensure_ground_classification` tự động khôi phục điểm mặt đất và dựng DTM chính xác.
8. **Edge-case Đám mây điểm suy biến thẳng hàng / ít điểm (AUD-03):** Kiểm tra fallback `QhullError` sang `NearestNDInterpolator` không crash, và file $< 10$ điểm trả đúng lỗi `400`.
9. **Edge-case Ngưỡng chiều cao cực đại (`min_tree_height = 15.0` trên cụm cây thấp → `0` cây):** Pipeline hoàn tất sạch với `tree_count == 0`, `total_agb_kg == 0`, GeoJSON hợp lệ (`features: []`).
10. **Edge-case Bảo mật Path Traversal (AUD-06):** Gọi `/api/exports/mixed_conifer/..%2F..%2Frequirements.txt` trả `404`.
11. **Edge-case Dải bay nghiêng $45^\circ$ (AUD-04):** Tạo đám mây điểm hình dải chéo hẹp → xác nhận `area_ha` tính sát diện tích dải thực tế chứ không phình to theo khung chữ nhật bao.
12. Kiểm tra tải thực tế toàn bộ 6 định dạng xuất `.tif`, `.geojson`, `.csv` và đọc lại bằng `rasterio` / `csv.DictReader`.

#### [MODIFY] frontend/e2e/forest-gis3d.spec.ts
Nâng cấp lên **14 Test Cases độc lập (`TC01` – `TC14`)**, lưu ảnh chụp màn hình sắc nét cho toàn bộ các kịch bản vào cả `D:\sources\forest-lidar-gis3d\docs\qa_screenshots\` và thư mục Artifact của hội thoại:

1. **`TC01` — Khởi chạy & Kiểm chứng Pixel thực trên WebGL Canvas:** Xác nhận `MixedConifer` tải xong, đọc trực tiếp dữ liệu pixel từ `<canvas>` WebGL xác nhận có hàng nghìn pixel màu tán rừng/địa hình khác màu nền `#0b1220` (chứng minh không phải khung hình đen/trắng).
2. **`TC02` — Khóa cứng `LOD0 → LOD1 → LOD2 → LOD3` & Kiểm chứng thay đổi hình ảnh + Số tam giác:** Xác nhận `Triangles(LOD0) < Triangles(LOD1) < Triangles(LOD2) < Triangles(LOD3)` và chữ ký pixel trên canvas thay đổi thực sự giữa các cấp LOD.
3. **`TC03` — Chế độ `Auto LOD` theo khoảng cách Camera (`38m`, `85m`, `165m`, `260m`):** Xác nhận phân bố cây dịch chuyển tự động từ `L3/L2` ở cự ly gần sang `L1/L0` ở cự ly toàn cảnh.
4. **`TC04` — Mô hình bề mặt `DTM` (Khối / Lưới TIN / Tắt) & `DSM` (Phủ tán / Lưới TIN) + 5 chế độ màu Point Cloud:** Kiểm tra chuyển đổi đủ cả 5 bảng màu (`chm`, `elevation`, `classification`, `tree_id`, `intensity`) và cập nhật chú giải HUD.
5. **`TC05` — Mặt cắt dọc 3D (`Cross-Section 50%`) & Kiểm chứng Raycaster không bắt trúng vùng đã cắt (AUD-08):** Kéo thanh trượt về `50%`, click vào nửa bên phải đã bị cắt ẩn xác nhận **không** bắt nhầm cây vô hình, sau đó khôi phục `100%`.
6. **`TC06` — Click chọn cây trực tiếp trên cảnh WebGL 3D & Đóng thẻ `TreeInspectorCard`:** Dùng Raycasting click trực tiếp vào vùng tán cây trung tâm trên `<canvas>` 3D (hoặc quét điểm tâm cây chiếu lên màn hình) để mở `TreeInspectorCard`, xác nhận không chồng lấp HUD và nút đóng `X` hoạt động đúng.
7. **`TC07` — Tương tác đồng bộ Bản đồ GIS 2D (`Map2DPanel`):** Click vào một vị trí khác trên `<canvas>` bản đồ 2D, xác nhận tọa độ tâm nhìn 3D cập nhật tương ứng và chuyển đổi mượt giữa chế độ `CHM` và `Sinh khối`.
8. **`TC08` — Upload file `.laz` hợp lệ trực tiếp trên giao diện Web:** Đính kèm một bản sao file `.laz` qua nút Upload trên Sidebar, xác nhận dataset mới xuất hiện trong danh sách chọn và tự động dựng cảnh 3D thành công.
9. **`TC09` — Edge-Case Upload file `.laz` hỏng / giả mạo trên giao diện Web (AUD-02):** Upload một file giả `corrupt_test.laz` chứa dữ liệu không hợp lệ, xác nhận `[data-testid="error-banner"]` hiển thị thông báo lỗi rõ ràng, `loading-overlay` tắt sạch, và ứng dụng vẫn tiếp tục tương tác bình thường!
10. **`TC10` — Edge-Case Cực trị tham số & Trạng thái bật/tắt toàn bộ lớp (`0 Triangles / 0 Points`):** Tắt đồng thời Point Cloud, DTM, DSM và Trees → xác nhận `Triangles: 0`, `Points: 0` không lỗi; bật lại đầy đủ các lớp → phục hồi đúng số lượng ban đầu.
11. **`TC11` — Edge-Case Đua bất đồng bộ khi chuyển nhanh Dataset liên tiếp (AUD-07):** Kích hoạt chọn `megaplot` rồi lập tức chọn về `mixed_conifer` ngay trong 100ms → xác nhận sau khi tải xong cảnh cuối cùng hiển thị đúng `Mixed Conifer Forest (Benchmark)` (`201` cây), không bị phản hồi chậm của `megaplot` ghi đè.
12. **`TC12` — Chuyển sang `Megaplot` + Hệ sinh thái Nhiệt đới (`Chave 2014`) & Kiểm chứng hiệu năng:** Xác nhận tách `> 1000` cây, hiển thị mượt bản đồ nhiệt sinh khối 2D và phân bổ đồng thời cả 4 mức `LOD0..LOD3` khi zoom cận cảnh vào cây ưu thế.
13. **`TC13` — Kiểm chứng Cô lập Cache & Khớp số liệu Xuất GIS (AUD-01):** So sánh giá trị `AGB` của Cây `#1` trên giao diện ở chế độ `tropical` với dòng đầu tiên tải thực tế từ link `forest_inventory.csv`, sau đó chuyển sang `conifer` (cache hit) và tải lại link `forest_inventory.csv` mới → xác nhận giá trị `agb_kg` trong hai file CSV khác nhau và **khớp chính xác tuyệt đối 1:1** với con số hiển thị trên UI của từng chế độ!
14. **`TC14` — Kiểm tra toàn vẹn cả 6 tệp xuất GIS (`.tif`, `.geojson`, `.csv`) & 0 lỗi Console / PageError:** Xác nhận toàn bộ 6 liên kết xuất trả `HTTP 200`, dung lượng hợp lệ, GeoJSON parse thành công, và mảng `pageErrors` / `consoleErrors` hoàn toàn rỗng.

---

## 4. Lộ Trình 5 Phase Dành Cho Hydrogen Thực Thi Tự Động (Execution Gates)

> [!WARNING]
> **Quy tắc bắt buộc khi Hydrogen thực thi:** Phải hoàn thành dứt điểm từng Phase và vượt qua lệnh Gate tương ứng trước khi sang Phase tiếp theo. Tuyệt đối không dùng lại tiến trình server đang chạy ở thư mục cũ `C:\Users\Admin\.gemini\antigravity\scratch\...`.

- **Phase 1 — Dừng Server cũ & Khởi tạo Workspace sạch tại `D:\sources\forest-lidar-gis3d`:**
  1. Dừng các tiến trình `uvicorn` (cổng `8000`) và `vite` / `node` (cổng `5173`) đang chạy từ thư mục `scratch` cũ.
  2. Sao chép mã nguồn và dữ liệu `MixedConifer.laz`, `Megaplot.laz` sang `D:\sources\forest-lidar-gis3d`.
  3. Tại `D:\sources\forest-lidar-gis3d\backend`: chạy `python -m venv .venv` và `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`.
  4. Tại `D:\sources\forest-lidar-gis3d\frontend`: chạy `npm install` (bao gồm `@playwright/test`).
  - **Gate 1:** Xác nhận `D:\sources\forest-lidar-gis3d\backend\.venv\Scripts\python.exe -c "import laspy, rasterio, fastapi; print('OK')"` in ra `OK` và `D:\sources\forest-lidar-gis3d\frontend\node_modules\.bin\playwright.cmd --version` trả về phiên bản hợp lệ.

- **Phase 2 — Gia cố Backend (`AUD-01` → `AUD-06`) & Vượt Gate `pytest` 12 bài test:**
  1. Áp dụng toàn bộ bản vá vào `lidar_io.py`, `surface_models.py`, `tree_segmentation.py`, `biomass_estimator.py`, `gis_exporter.py`, `orchestrator.py`, `main.py`.
  2. Viết bộ kiểm thử mở rộng 12 bài test trong `D:\sources\forest-lidar-gis3d\backend\tests\test_pipeline.py`.
  - **Gate 2:** Chạy `.\.venv\Scripts\pytest.exe tests\test_pipeline.py -v` tại `D:\sources\forest-lidar-gis3d\backend` đạt **12 / 12 PASSED**.

- **Phase 3 — Gia cố Frontend & Three.js (`AUD-07` → `AUD-09`) & Vượt Gate Build:**
  1. Áp dụng bản vá `AbortController` / `requestSeqRef` (`App.tsx`, `api.ts`), lọc `Raycaster` theo `clippingPlane` (`ForestSceneManager.ts`), tối ưu `pointTexture` (`PointCloudLayer.ts`), cập nhật đường dẫn tải `{digest}/{filename}` và trạng thái `0` cây (`BiomassDashboard.tsx`).
  - **Gate 3:** Chạy `npx tsc --noEmit && npm run build` tại `D:\sources\forest-lidar-gis3d\frontend` đạt **0 lỗi biên dịch**.

- **Phase 4 — Chạy Nghiệm thu Playwright E2E 14 Test Cases & Kiểm tra Trực quan Ảnh chụp:**
  1. Khởi chạy đồng thời Backend (`uvicorn` cổng `8000`) và Frontend (`npm run dev` cổng `5173`) **từ `D:\sources\forest-lidar-gis3d`**.
  2. Cập nhật `D:\sources\forest-lidar-gis3d\frontend\e2e\forest-gis3d.spec.ts` với đủ **14 test cases (`TC01`–`TC14`)**, lưu ảnh chụp của từng test case vào `D:\sources\forest-lidar-gis3d\docs\qa_screenshots\` và sao lưu sang thư mục Artifact `C:\Users\Admin\.gemini\antigravity\brain\82e23a36-54d6-498c-bc7a-5470c7df369d\qa_screenshots\`.
  3. Chạy `npx playwright test --reporter=list` và dùng công cụ `read_file` mở kiểm tra trực tiếp từng tấm ảnh chụp để đảm bảo không có lỗi hiển thị, chồng chữ hay khung hình trống.
  - **Gate 4:** Toàn bộ **14 / 14 Playwright tests PASSED**, **0 lỗi Console/PageError**, đầy đủ ảnh chụp minh chứng đã được kiểm tra bằng mắt.

- **Phase 5 — Đóng gói Hồ sơ Đồ án & Cập nhật `walkthrough.md`:**
  1. Xuất tệp tài liệu tổng hợp `D:\sources\forest-lidar-gis3d\docs\TECHNICAL_SPEC_AND_QA_REPORT.md` (gồm kiến trúc hệ thống, công thức toán học, 3 bảng đặc tả module/hàm/LOD đã đồng bộ theo bản gia cố mới và ma trận kết quả 12 `pytest` + 14 `Playwright` test cases) ngay trong workspace để bạn tiện nộp bài hoặc xuất PDF.
  2. Cập nhật `walkthrough.md` trong thư mục Artifact nhúng đầy đủ ảnh chụp nghiệm thu từ bộ 14 test cases mới.

---

## 5. Lệnh Kiểm Thử Nghiệm Thu Đầu-Cuối (Verification Plan)

```powershell
# 1. Backend Unit, Integration & Edge-Case Suite (12 tests)
cd D:\sources\forest-lidar-gis3d\backend
.\.venv\Scripts\pytest.exe tests\test_pipeline.py -v

# 2. Frontend Type-Check & Production Bundle
cd D:\sources\forest-lidar-gis3d\frontend
npx tsc --noEmit
npm run build

# 3. Full 14-Case Playwright Acceptance & Edge-Case Suite
npx playwright test --reporter=list
```

