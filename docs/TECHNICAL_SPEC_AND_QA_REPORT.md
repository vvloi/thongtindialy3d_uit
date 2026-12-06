# Hồ Sơ Kỹ Thuật & Báo Cáo Kiểm Định Hệ Thống: Forest LiDAR GIS 3D

**Đề tài 15 (Môi trường & Tài nguyên):** Ứng dụng GIS 3D trong quản lý rừng và ước tính trữ lượng sinh khối từ dữ liệu quét laser hàng không (LiDAR) — bao gồm mô hình **Point Cloud**, mô hình **Surface (DTM/DSM/CHM/TIN)**, mô hình **Đa mức chi tiết (LOD0–LOD3)** và **Ước tính Sinh khối (AGB) & Carbon**.

**Workspace chính thức:** `D:\sources\forest-lidar-gis3d`

**Phiên bản tài liệu:** Phase 1 (Pipeline) → Phase 2 (QA Hardening `AUD-01…09`) → **Phase 3 (Enhancement: mô hình 3D thực vật, đế địa chất, vòm trời, làm sạch UI/code `ENH-01…08`)**.

**Tài liệu liên quan:** [Tổng kết Phase 3 (Walkthrough)](./WALKTHROUGH_PHASE3.md) · [Kế hoạch kiến trúc Phase 1](./IMPLEMENTATION_PLAN.md) · [Báo cáo Audit Phase 2](./QA_HARDENING_PLAN.md) · [Ảnh đề bài #15](./topic_15_requirement.png)

---

## 1. Kiến Trúc Tổng Thể & Cơ Sở Toán Học – Thuật Toán

### 1.1. Luồng xử lý dữ liệu từ LiDAR thô đến WebGIS 3D

```mermaid
flowchart TD
    A["Dữ liệu thô LiDAR (.las / .laz)"] --> B["1. Đọc & Xác thực Header + Lọc nhiễu SOR (cKDTree) + Ground Class 2"]
    B --> C["2a. Nội suy DTM (TIN Linear + Nearest Fallback) & Diện tích vùng quét thực"]
    B --> D["2b. Nội suy DSM cực đại + Khử hố (Pit-free)"]
    C --> E["3. CHM = max(0, DSM - DTM) & Chuẩn hóa Z_norm = max(0, Z - DTM)"]
    D --> E
    E --> F["4. Tách cá thể cây (Variable Window Maxima + Watershed)"]
    F --> G["5. Dựng hình học 4 cấp độ chi tiết (LOD0, LOD1, LOD2, LOD3)"]
    F --> H["6a. Sinh khối & Carbon cấp cá thể cây (Jucker 2017 / Chave 2014)"]
    E --> I["6b. Sinh khối cấp ô lưới 10m x 10m (ABA - Asner & Mascaro 2014)"]
    G --> J["7. Cô lập Cache & Xuất chuẩn GIS theo Digest (.tif, .geojson, .csv)"]
    H --> J
    I --> J
    J --> K["8. WebGIS 3D (Three.js Z-up) + Cây thực vật ez-tree + Đế địa chất + Vòm trời + Bản đồ 2D"]
```

### 1.2. Hệ phương trình toán học chuẩn hóa

1. **Mô hình chiều cao tán & Chuẩn hóa điểm:**
   $$\text{CHM}(x, y) = \max\bigl(0,\; \text{DSM}(x, y) - \text{DTM}(x, y)\bigr), \qquad Z_{\text{norm}, p} = \max\bigl(0,\; Z_p - \text{DTM}(X_p, Y_p)\bigr)$$
2. **Bán kính cửa sổ tìm ngọn cây thích nghi (*Popescu & Wynne, 2004*):**
   $$r(H) = \max\bigl(1.2,\; 0.85 + 0.055 \cdot H\bigr)\text{ (m)}$$
3. **Đường kính ngang ngực ($\text{DBH}$, cm) & Sinh khối khô trên mặt đất ($\text{AGB}$, kg/cây):**
   $$\text{DBH}_i = 0.557 \cdot (H_i \times CD_i)^{0.809}$$
   $$\text{AGB}_i = \begin{cases} 0.109 \cdot (H_i \times CD_i)^{1.790} \cdot \left(\dfrac{\rho}{0.45}\right) & \text{(Chế độ Conifer — Jucker et al., 2017)} \\[8pt] 0.0673 \cdot \bigl(\rho \cdot \text{DBH}_i^2 \cdot H_i\bigr)^{0.976} & \text{(Chế độ Tropical — Chave et al., 2014)} \end{cases}$$
4. **Hồi quy cấu trúc tán cấp ô lưới $10\text{ m} \times 10\text{ m}$ (ABA):**
   $$\text{AGB}_{\text{ABA}, k}\text{ (tấn/ha)} = 1.45 \cdot \text{CC}_k \cdot H_{95, k}^{1.65} \cdot \left(\frac{\rho}{0.50}\right)$$
5. **Quy đổi Trữ lượng Carbon & $\text{CO}_{2\text{e}}$ (IPCC):**
   $$C_i = 0.47 \times \text{AGB}_i, \qquad \text{CO}_{2\text{e}, i} = \frac{44}{12} \times C_i \approx 3.6667 \times C_i$$
6. **Chuẩn hóa mô hình cây thực vật (ez-tree) theo số đo LiDAR (Phase 3):** mỗi nguyên mẫu được chuẩn hóa về chiều cao 1 và bán kính tán 1 trong hệ `Z-up`, sau đó co giãn theo từng cây:
   $$s_{xy,i} = \max\bigl(0.95,\; k_{\text{biome}} \cdot CD_i\bigr), \qquad s_{z,i} = H_i, \qquad \theta_i = (\text{tree\_id}_i \cdot 2.39996) \bmod 2\pi$$
   với $k_{\text{conifer}} = 0.56$, $k_{\text{tropical}} = 0.58$; góc $\theta_i$ (góc vàng) giúp các cây cùng nguyên mẫu không trông giống hệt nhau.

---

## 2. Bộ Bảng Đặc Tả Kiến Trúc & Mã Nguồn (Phục Vụ Báo Cáo Đồ Án)

### 2.1. Bảng tổng quan phân hệ và danh mục tệp mã nguồn

| STT | Phân hệ | Tệp mã nguồn | Thư viện / Công nghệ chính | Chức năng & Vai trò trong hệ thống GIS 3D |
| :---: | :--- | :--- | :--- | :--- |
| 1 | **Thu thập dữ liệu** | `backend/scripts/download_sample_lidar.py` | `urllib`, `pathlib` | Tải tự động 2 bộ dữ liệu LiDAR chuẩn (`MixedConifer.laz`, `Megaplot.laz`) về `backend/data/raw/`. |
| 2 | **Đọc, Xác thực & Tiền xử lý Point Cloud** | `backend/app/pipeline/lidar_io.py` | `laspy[lazrs]`, `numpy`, `scipy.spatial.cKDTree` | Giải nén `.las`/`.laz`; kiểm tra toàn vẹn (`InvalidLidarDataError`); khử nhiễu SOR; tự tách lớp mặt đất (Class 2) khi dữ liệu chưa phân loại; tịnh tiến về gốc tọa độ cục bộ giữ `origin_utm`. |
| 3 | **Mô hình hóa bề mặt 3D** | `backend/app/pipeline/surface_models.py` | `scipy.interpolate`, `scipy.ndimage` | Nội suy **DTM** bằng TIN (fallback khi `QhullError`), **Pit-free DSM**, **CHM**, $Z_{\text{norm}}$ và `footprint_area_ha` bằng `binary_dilation`. |
| 4 | **Phân đoạn cá thể cây (ITD)** | `backend/app/pipeline/tree_segmentation.py` | `scikit-image`, `scipy.ndimage`, `shapely` | Dò ngọn cây theo cửa sổ thích nghi; *Marker-Controlled Watershed*; đa giác tán hợp lệ (`Polygon.is_valid`); gán nhãn điểm 3D theo `tree_id`. |
| 5 | **Xây dựng đa mức chi tiết (LOD)** | `backend/app/pipeline/lod_builder.py` | `numpy`, `scipy.spatial.ConvexHull` | Dữ liệu hình học LOD: `LOD0` (đa giác 2.5D), tham số `LOD2`, vỏ tán sinh trắc `LOD3` (`ConvexHull` chia mịn $\ge 128$ tam giác). |
| 6 | **Ước tính Sinh khối & Carbon** | `backend/app/pipeline/biomass_estimator.py` | `numpy` | $\text{DBH}$, $\text{AGB}$, Carbon, $\text{CO}_2\text{e}$ từng cây (*Jucker 2017* / *Chave 2014*) và lưới ABA $10\text{ m} \times 10\text{ m}$. |
| 7 | **Xuất chuẩn dữ liệu GIS** | `backend/app/pipeline/gis_exporter.py` | `rasterio`, `affine`, `json`, `csv` | Xuất 6 tệp GIS vào thư mục cô lập theo `digest`. GeoTransform dựng trực tiếp bằng `Affine(res, 0, west, 0, -res, north)` (loại bỏ 12 cảnh báo `PendingDeprecationWarning` của `from_origin`). |
| 8 | **Điều phối & REST API** | `backend/app/pipeline/orchestrator.py`, `backend/app/main.py` | `FastAPI`, `Pydantic`, `laspy` | Điều phối pipeline, phục vụ JSON cache (`run_forest_pipeline_json`), xác thực header upload (≤ 200 MB), chống path-traversal bằng `Path.is_relative_to()`. |
| 9 | **Nhân đồ họa WebGIS 3D** | `frontend/src/three/ForestSceneManager.ts` | `Three.js` (WebGL2), `OrbitControls` | Cảnh 3D `Z-up`; tone mapping `ACESFilmic`; ánh sáng mặt trời + bán cầu; **vòm trời khí quyển** (shader gradient + quầng mặt trời) và chế độ **Studio tối** (`setEnvironmentMode`); mặt cắt dọc; Raycaster lọc theo miền cắt; tắt ShadowMap khi chạy WebGL phần mềm. |
| 10 | **Thư viện cây thực vật (Phase 3)** | `frontend/src/three/ProceduralTreePool.ts` | `@dgreenheck/ez-tree` 1.1.0 (MIT) | Sinh **pool nguyên mẫu dùng chung** (3 biến thể × 2 cấp chi tiết mỗi biome) thay vì sinh 1.110 cây riêng lẻ: Lá kim = `Pine Medium/Large`; Nhiệt đới/lá rộng = `Oak Medium`, `Ash Large`, `Oak Large`. Xoay `+Y → +Z`, chuẩn hóa đơn vị, vật liệu PBR vỏ cây (map/normal/AO/roughness) + lá alpha-test, gắn `clippingPlanes`. |
| 11 | **Lớp Point Cloud & Surface** | `frontend/src/three/PointCloudLayer.ts`, `SurfaceMeshLayer.ts` | `Three.js` | Point Cloud 5 chế độ màu; DTM tô màu **hypsometric + độ dốc**; **đường đồng mức kép** (`2m` phụ / `10m` cái); **đế địa chất 3D** (vách tầng đất – tầng đá + đáy, bị cắt đúng theo mặt cắt dọc). |
| 12 | **Quản lý LOD & Tương tác cây** | `frontend/src/three/TreeLodLayer.ts` | `THREE.LOD`, `Raycaster` | `LOD0` vết tán bản đồ; `LOD1` lăng trụ tô dải theo chiều cao + viền đỉnh; `LOD2` cây ez-tree trung bình; `LOD3` cây ez-tree chi tiết + vỏ tán LiDAR (proxy vô hình phục vụ raycast). Beacon chọn cây dạng vòng trắc địa + vạch phương vị. |
| 13 | **Bảng màu dùng chung** | `frontend/src/utils/colorRamps.ts` | — | Một nguồn duy nhất cho `CHM`, `Elevation`, `Hypsometric`, `Biomass`, `ASPRS`, `Tree ID` (trước đây trùng lặp ở 3 tệp). |
| 14 | **Giao diện Workstation** | `frontend/src/App.tsx`, `frontend/src/components/*.tsx`, `frontend/src/index.css` | `React`, `TypeScript`, `Canvas 2D`, `Recharts` | Bố cục 3 cột có thể **thu/mở 2 dock**; thanh công cụ viewport (Vòm trời / Studio tối / Reset View / Chụp 3D); toàn bộ style chuyển về lớp CSS (0 inline `style={{…}}`). |

### 2.2. Bảng đặc tả các hàm xử lý cốt lõi (Core Functions)

| STT | Tên hàm & Tệp | Đầu vào (`Input`) | Thuật toán & Xử lý cốt lõi | Đầu ra (`Output`) |
| :---: | :--- | :--- | :--- | :--- |
| 1 | `load_and_clean_lidar()` (`lidar_io.py`) | `las_path`, `sor_k`, `sor_std` | Giải mã, xác thực $\ge 10$ điểm hữu hạn, khử nhiễu SOR, chuẩn hóa intensity an toàn, tách ground Class 2, tịnh tiến gốc cục bộ. | `CleanedPointCloud` |
| 2 | `build_dtm_dsm_chm()` (`surface_models.py`) | `xyz_local`, `classification`, `grid_res` | TIN Delaunay (fallback `NearestNDInterpolator`), Pit-free DSM + lọc trung vị, CHM, `footprint_area_ha`. | `SurfaceModels` |
| 3 | `segment_individual_trees()` (`tree_segmentation.py`) | `xyz_local`, `surfaces`, `min_tree_height` | Cực đại cục bộ cửa sổ biến thiên, `watershed`, `find_objects`, `find_contours`, đa giác hợp lệ. | `SegmentationResult` |
| 4 | `generate_tree_lods()` (`lod_builder.py`) | `trees`, `xyz_local`, `z_norm`, `dbh_map`, `biome` | `LOD0`, tham số `LOD2` (`cone`/`ellipsoid`), `ConvexHull` chia mịn $\ge 128$ tam giác (`LOD3`). | `dict[int, TreeLodGeometry]` |
| 5 | `estimate_forest_biomass()` (`biomass_estimator.py`) | `trees`, `surfaces`, `xyz_local`, `biome`, `wood_density` | *Jucker 2017* / *Chave 2014* trên `footprint_area_ha` thực + lưới ABA. | `ForestBiomassOutput` |
| 6 | `run_forest_pipeline_json()` (`orchestrator.py`) | `ProcessRequest` | Cô lập kết quả & 6 tệp GIS theo `digest`, phục vụ JSON đã lưu. | JSON `SceneBundleResponse` |
| 7 | `ProceduralTreePool.getBiomePool()` (`ProceduralTreePool.ts`) | `BiomeMode` | Sinh 6 cây ez-tree/biome một lần, sao chép `BufferGeometry`, `rotateX(π/2)`, chuẩn hóa đơn vị, dựng vật liệu PBR, cache theo biome. | `BiomeArchetypeSet` |
| 8 | `buildGeologicalPlinth()` (`SurfaceMeshLayer.ts`) | `surfaces`, chỉ số lưới, `zBase` | Duyệt chu vi lưới DTM ngược chiều kim đồng hồ, dựng vách 2 tầng (đất / đá) xuống `zBase = z_min − max(5.5, 0.24·Δz)` và đáy. | `BufferGeometry` |
| 9 | `ForestSceneManager.handlePointerUp()` (`ForestSceneManager.ts`) | `PointerEvent` | Chiếu tia, bỏ giao điểm ngoài mặt cắt `distanceToPoint(p) >= -1e-4`, xác định `treeId`, hiển thị beacon. | `onSelectTree` |

### 2.3. Bảng đối chiếu 4 cấp độ chi tiết LOD (Phase 3)

| Cấp độ | Chuẩn CityGML | Biểu diễn hình học 3D | Ngưỡng khoảng cách Camera | Tam giác / cây (ước tính, MixedConifer) |
| :---: | :--- | :--- | :---: | :---: |
| **LOD0** | *Planar / 2.5D Footprint* | Đa giác vết tán tô theo chiều cao + đường viền | $> 205\text{ m}$ | ~10 |
| **LOD1** | *Extruded Prism* | Lăng trụ đùn lên $H_i$, tô dải sáng dần theo chiều cao, viền đỉnh | $168 - 205\text{ m}$ | ~40 |
| **LOD2** | *Botanical Prototype (mid)* | Cây `ez-tree` trung bình (thân + cành + thẻ lá) co giãn theo $H_i$, $CD_i$ | $66 - 168\text{ m}$ | ~640 |
| **LOD3** | *Botanical + LiDAR Crown* | Cây `ez-tree` chi tiết + vỏ tán `ConvexHull` từ điểm LiDAR thật (dùng cho raycast) | $< 66\text{ m}$ | ~2.400 (lá kim) / ~7.500 (lá rộng) |

Tổng tam giác đo trực tiếp trên HUD khi khóa từng cấp (`TC02`, MixedConifer, 201 cây, đã gồm DTM + đế địa chất): **`69,299 < 74,954 < 195,116 < 548,274`**.

---

## 3. Tổng Kết Rà Soát Lỗi & Gia Cố

### 3.1. Phase 2 — Gia cố Edge-Case (`AUD-01` – `AUD-09`)

| Mã | Mức độ | Vấn đề | Khắc phục & Kiểm chứng |
| :--- | :---: | :--- | :--- |
| **AUD-01** | Cao | Tệp xuất ghi đè chung thư mục khi đổi `conifer` ↔ `tropical`. | Cô lập theo `{digest}/`; `pytest` 04 & `TC13`. |
| **AUD-02** | Cao | Upload lưu file hỏng/rỗng chỉ dựa vào phần mở rộng. | Streaming ≤ 200 MB + xác thực header; `pytest` 05 & `TC09`. |
| **AUD-03** | Cao | Crash `QhullError` khi điểm thẳng hàng / $< 10$ điểm. | `InvalidLidarDataError` → HTTP 400 + fallback; `pytest` 07. |
| **AUD-04** | Trung bình | `area_ha` theo khung bao làm sai mật độ trên dải quét nghiêng. | `binary_dilation`; `pytest` 10. |
| **AUD-05** | Trung bình | Đa giác `LOD0` tự cắt. | `Polygon.is_valid` + fallback; `pytest` 02. |
| **AUD-06** | Thấp | Kiểm tra đường dẫn bằng `.startswith()`. | `Path.is_relative_to()`; `pytest` 09. |
| **AUD-07** | Cao | Đổi nhanh dataset bị response chậm ghi đè. | `AbortController` + `requestSeqRef`; `TC11`. |
| **AUD-08** | Trung bình | Raycaster bắt cây ẩn sau mặt cắt. | Lọc theo `clippingPlane`; `TC05`. |
| **AUD-09** | Trung bình | Trường hợp `0` cây & tạo lại `CanvasTexture`. | Trạng thái rỗng + tái dùng texture; `pytest` 08 & `TC10`. |

### 3.2. Phase 3 — Nâng cấp mô hình 3D & làm sạch mã (`ENH-01` – `ENH-08`)

| Mã | Hạng mục | Trước | Sau | Kiểm chứng |
| :--- | :--- | :--- | :--- | :--- |
| **ENH-01** | Mô hình cây | Nón / ellipsoid + trụ thô | Cây thực vật `@dgreenheck/ez-tree` (cành phân nhánh, vỏ PBR, thẻ lá alpha), khác hình thái giữa lá kim và lá rộng | `TC02`, `TC15` |
| **ENH-02** | Hiệu năng cây | — | Pool 6 nguyên mẫu/biome dùng chung geometry & material (không sinh 1.110 cây riêng) | `TC12` (Megaplot 1.110 cây) |
| **ENH-03** | Địa hình | DTM nâu đơn sắc, 1 lớp đồng mức | Hypsometric + che sáng theo độ dốc, đồng mức `2m`/`10m`, **đế địa chất 3D** | `TC03`, `TC05`, `TC16` |
| **ENH-04** | Môi trường | Nền phẳng `#0b1220` | Vòm trời khí quyển + `ACESFilmic`, chuyển **Vòm trời ↔ Studio tối** | `TC16` |
| **ENH-05** | Giao diện | Inline style, icon nhiều màu, nút gradient, badge thừa | Workstation tối giản, 1 màu nhấn teal, 0 inline style, thu/mở dock | `TC17` |
| **ENH-06** | Mã trùng lặp | Hàm ramp màu lặp ở 3 tệp | Gộp vào `utils/colorRamps.ts` | Rà soát `Select-String`: 0 hàm trùng |
| **ENH-07** | Cảnh báo / rác | 12 cảnh báo `rasterio`; thư mục scratch trùng; cache test `custom_pytest_*` tồn đọng | `Affine` trực tiếp; xóa bản sao scratch; `pytest`/Playwright tự dọn cache tạm; thêm `.gitignore` | `pytest` 12/12 |
| **ENH-08** | Đóng gói | 1 bundle 5,1 MB (cảnh báo chunk) | Tách `three` / `recharts` / `eztree` / app (`manualChunks`) | `npm run build` sạch cảnh báo |

---

## 4. Kết Quả Kiểm Định Tự Động & Bằng Chứng Ảnh Chụp

- **Backend `pytest tests/test_pipeline.py -v`:** **12 / 12 PASSED** (`25.20s`), không còn cảnh báo `rasterio` (còn 1 cảnh báo từ thư viện `starlette.testclient`, ngoài phạm vi mã dự án).
- **Frontend `tsc && vite build`:** **0 lỗi TypeScript**, build thành công, không cảnh báo chunk.
- **Playwright E2E (`@playwright/test` 1.65.2, Google Chrome, WebGL thật):** **18 / 18 PASSED** (`4.8m`), **0 lỗi Console / PageError ngoài ý muốn** (kiểm tại `TC14` và `TC18`).

| Test Case | Nội dung kiểm định | Ảnh chụp minh chứng |
| :--- | :--- | :--- |
| `TC01` | Nạp `MixedConifer`, kiểm chứng pixel thực trên WebGL Canvas | [tc01_initial_webgl_pixels.png](./qa_screenshots/tc01_initial_webgl_pixels.png) |
| `TC02` | `LOD0 < LOD1 < LOD2 < LOD3` (`69,299 < 74,954 < 195,116 < 548,274`), LOD3 > 350k | [tc02_lod0.png](./qa_screenshots/tc02_lod0.png) · [tc02_lod1.png](./qa_screenshots/tc02_lod1.png) · [tc02_lod2.png](./qa_screenshots/tc02_lod2.png) · [tc02_lod3.png](./qa_screenshots/tc02_lod3.png) |
| `TC03` | Auto LOD theo khoảng cách (`38m` vs `260m`) | [tc03_auto_lod_near_38m.png](./qa_screenshots/tc03_auto_lod_near_38m.png) · [tc03_auto_lod_far_260m.png](./qa_screenshots/tc03_auto_lod_far_260m.png) |
| `TC04` | Lưới TIN DTM + phủ tán DSM + đủ 5 bảng màu Point Cloud | [tc04_surfaces_tin_dsm_asprs.png](./qa_screenshots/tc04_surfaces_tin_dsm_asprs.png) |
| `TC05` | Mặt cắt dọc `50%` cắt cả cây ez-tree + đế địa chất; Raycaster từ chối vùng đã cắt | [tc05_cross_section_50_raycast_guard.png](./qa_screenshots/tc05_cross_section_50_raycast_guard.png) |
| `TC06` | Click trực tiếp lên cây trong Canvas 3D & đóng thẻ inspector | [tc06_canvas_click_tree_inspector.png](./qa_screenshots/tc06_canvas_click_tree_inspector.png) |
| `TC07` | Điều hướng Bản đồ GIS 2D & chuyển CHM / Sinh khối | [tc07_map2d_interaction.png](./qa_screenshots/tc07_map2d_interaction.png) |
| `TC08` | Upload `.laz` hợp lệ từ UI | [tc08_upload_valid_laz.png](./qa_screenshots/tc08_upload_valid_laz.png) |
| `TC09` | Chặn `.laz` hỏng (`HTTP 400`) + thông báo lỗi | [tc09_upload_corrupt_error_banner.png](./qa_screenshots/tc09_upload_corrupt_error_banner.png) |
| `TC10` | Tắt toàn bộ lớp (`Triangles: 0`, `Points: 0`) & khôi phục | [tc10_all_layers_off_zero_state.png](./qa_screenshots/tc10_all_layers_off_zero_state.png) |
| `TC11` | Chuyển nhanh `Megaplot → MixedConifer` chống race | [tc11_race_condition_mixed_conifer_wins.png](./qa_screenshots/tc11_race_condition_mixed_conifer_wins.png) |
| `TC12` | `Megaplot` + `Nhiệt đới (Chave)` (`1,110` cây) + LOD hỗn hợp | [tc12_megaplot_tropical_mixed_lods.png](./qa_screenshots/tc12_megaplot_tropical_mixed_lods.png) |
| `TC13` | Cô lập cache & đối chiếu `.csv` giữa `Tropical` vs `Conifer` | [tc13_cache_export_isolation_conifer.png](./qa_screenshots/tc13_cache_export_isolation_conifer.png) |
| `TC14` | Xác thực 6 tệp xuất GIS & 0 lỗi | [tc14_final_exports_verified.png](./qa_screenshots/tc14_final_exports_verified.png) |
| `TC15` **(mới)** | Cây ez-tree LOD3 cận cảnh: lá kim (> 400k tam giác) vs lá rộng, chữ ký pixel khác nhau | [tc15_botanical_eztree_conifer_lod3.png](./qa_screenshots/tc15_botanical_eztree_conifer_lod3.png) · [tc15_botanical_eztree_broadleaf_lod3.png](./qa_screenshots/tc15_botanical_eztree_broadleaf_lod3.png) |
| `TC16` **(mới)** | Chuyển Vòm trời → Studio tối (độ sáng dải trời giảm > 12 đơn vị luma), cây + đế địa chất vẫn hiển thị | [tc16_studio_backdrop_geological_plinth.png](./qa_screenshots/tc16_studio_backdrop_geological_plinth.png) |
| `TC17` **(mới)** | Thu 2 dock → viewport rộng thêm > 500 px; mở lại ở `1200×800` không tràn ngang | [tc17_fullbleed_workstation_viewport.png](./qa_screenshots/tc17_fullbleed_workstation_viewport.png) |
| `TC18` **(mới)** | Độ nhạy tham số: lưới `1.0m` + chiều cao tối thiểu `5.0m` → số cây giảm (201 → 188), khôi phục mặc định, 0 lỗi log | [tc18_parameter_sensitivity_reprocess.png](./qa_screenshots/tc18_parameter_sensitivity_reprocess.png) |

---

## 5. Giới Hạn Đã Biết

- **FPS trong ảnh chụp thấp (0–3):** Playwright chạy Chrome headless với WebGL phần mềm (SwiftShader). Trên GPU thật, ShadowMap được bật và FPS cao hơn nhiều; con số này không phản ánh hiệu năng trên máy người dùng.
- **Số draw call ở LOD3 khóa cứng:** mỗi cây gồm vài `Mesh` riêng (cành, lá, proxy). Với Megaplot (1.110 cây) khóa toàn bộ ở LOD3 sẽ nặng trên GPU yếu; chế độ **Auto LOD** (mặc định) giữ phần lớn cây ở LOD0–LOD2. Hướng nâng cấp tiếp theo: gộp theo nguyên mẫu bằng `THREE.InstancedMesh`.
- **Bundle `eztree` (~4 MB, gzip ~3 MB):** do thư viện nhúng texture vỏ/lá dạng base64. Có thể tối ưu bằng cách chỉ nạp texture của biome đang dùng.
- **Mô hình cây là nguyên mẫu co giãn:** hình dạng cành/lá mang tính minh họa thực vật; số đo định lượng (H, CD, AGB, Carbon) vẫn lấy hoàn toàn từ dữ liệu LiDAR, còn vỏ tán `ConvexHull` ở LOD3 là hình học đo thật.
