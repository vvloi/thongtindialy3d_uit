> [!NOTE]
> **Tài liệu thiết kế gốc (Phase 1):** Kế hoạch kiến trúc ban đầu trước khi di chuyển workspace về thư mục hiện tại và nâng cấp cây thực vật `@dgreenheck/ez-tree` ở Phase 3. Để đối chiếu bản cài đặt cuối cùng, xem [TECHNICAL_SPEC_AND_QA_REPORT.md](./TECHNICAL_SPEC_AND_QA_REPORT.md) và [WALKTHROUGH_PHASE3.md](./WALKTHROUGH_PHASE3.md).

# Kế Hoạch Triển Khai Đồ Án: Ứng Dụng GIS 3D Trong Quản Lý Rừng & Ước Tính Trữ Lượng Sinh Khối (LiDAR)

## 1. Mô Tả Bài Toán & Mục Tiêu Đề Tài (Đề Tài 15)

- **Lĩnh vực:** Môi trường & Tài nguyên
- **Tên đề tài:** Ứng dụng GIS 3D trong quản lý rừng và ước tính trữ lượng sinh khối (LiDAR)
- **Yêu cầu cốt lõi từ đề bài:**
  1. **Mô hình đám mây điểm (Point Cloud):** Đọc, lọc nhiễu, phân loại mặt đất – thực vật và chuẩn hóa độ cao dữ liệu quét laser hàng không (`.las` / `.laz`).
  2. **Mô hình bề mặt (Surface Models):** Nội suy và trực quan hóa 3D mô hình số độ cao mặt đất (**DTM/DEM**), mô hình số bề mặt (**DSM**), mô hình chiều cao tán rừng (**CHM = DSM − DTM**) dưới dạng cả Raster chuẩn GIS (GeoTIFF) và lưới tam giác 3D (**TIN / Surface Mesh**).
  3. **Mô hình đa mức chi tiết (LOD — Level of Detail):** Tách từng cá thể cây đơn lẻ (*Individual Tree Detection & Segmentation*) và tái tạo mô hình rừng 3D theo **4 cấp độ chi tiết chuẩn CityGML (`LOD0` → `LOD1` → `LOD2` → `LOD3`)** có khả năng chuyển đổi tự động theo khoảng cách camera và khóa mức thủ công để minh họa hiệu năng đồ họa 3D.
  4. **Ước tính trữ lượng sinh khối (AGB) & Carbon:** Tính toán sinh khối khô trên mặt đất (**AGB**), trữ lượng **Carbon** và lượng hấp thụ **$\text{CO}_2\text{e}$** ở cả **cấp độ từng cây đơn lẻ** (phương trình sinh trắc học toàn cầu *Jucker et al., 2017* & *Chave et al., 2014*) lẫn **cấp độ ô lưới (Area-Based Approach — ABA)** để lập bản đồ phân bố trữ lượng rừng (tấn/ha).

> [!NOTE]
> **Thư mục dự án:** `C:\Users\Admin\.gemini\antigravity\scratch\forest-lidar-gis3d`
> Sau khi dự án được khởi tạo, nên đặt thư mục này làm **Active Workspace** để tiện quản lý mã nguồn, chạy server và kiểm tra các tệp GIS xuất ra.

---

## 2. Kiến Trúc Hệ Thống & Cơ Sở Toán Học – Thuật Toán

### 2.1. Sơ đồ luồng xử lý dữ liệu (End-to-End Pipeline)

```mermaid
flowchart TD
    A["Dữ liệu thô LiDAR (.las / .laz)"] --> B["1. Tiền xử lý & Lọc nhiễu SOR + Phân loại mặt đất (Class 2)"]
    B --> C["2a. Nội suy bề mặt địa hình DTM (TIN / Linear + Nearest Fill)"]
    B --> D["2b. Nội suy bề mặt đỉnh tán DSM (Max-Z Grid + Khử hố Pit-free)"]
    C --> E["3. Mô hình chiều cao tán rừng CHM = max(0, DSM - DTM)"]
    D --> E
    B --> F["Chuẩn hóa độ cao đám mây điểm Z_norm = Z - DTM(X, Y)"]
    C --> F
    E --> G["4. Tách cá thể cây ITD (Variable Window Maxima + Watershed)"]
    F --> H["5. Sinh hình học 4 cấp độ chi tiết (LOD0, LOD1, LOD2, LOD3)"]
    G --> H
    G --> I["6a. Ước tính AGB & Carbon cấp cá thể cây (Jucker / Chave)"]
    F --> J["6b. Ước tính AGB cấp ô lưới ABA (Grid Metrics 10m x 10m)"]
    I --> K["7. Xuất file GIS chuẩn (GeoTIFF, GeoJSON, CSV) & Scene Bundle"]
    J --> K
    H --> K
    K --> L["8. Ứng dụng WebGIS 3D (Three.js Viewport + 2D GIS Map + Analytics)"]
```

### 2.2. Sơ đồ chiến lược Đa mức chi tiết (LOD — Level of Detail)

Áp dụng chuẩn mô hình hóa thực vật 3D của **OGC CityGML Vegetation (`SolitaryVegetationObject`)**:

```mermaid
flowchart LR
    L0["LOD0 (Khoảng cách > 220m): Đa giác ranh tán 2.5D trên mặt DTM + Tâm ngọn"] --> L1["LOD1 (120m - 220m): Khối lăng trụ đứng Extruded theo diện tích tán & chiều cao H"]
    L1 --> L2["LOD2 (55m - 120m): Mô hình tham số Thân trụ DBH + Tán Nón / Ellipsoid"]
    L2 --> L3["LOD3 (< 55m): Lưới đa diện 3D Convex-Hull bám sát cụm điểm LiDAR thật"]
```

### 2.3. Cơ sở công thức toán học tích hợp trong Code & Báo cáo

1. **Mô hình bề mặt & Chuẩn hóa chiều cao:**
   $$\text{CHM}(x, y) = \max\bigl(0,\; \text{DSM}(x, y) - \text{DTM}(x, y)\bigr), \qquad Z_{\text{norm}, p} = \max\bigl(0,\; Z_p - \text{DTM}(X_p, Y_p)\bigr)$$
2. **Bán kính cửa sổ tìm ngọn cây thích nghi (Variable Window Filter — Popescu & Wynne, 2004):**
   $$w(H) = \max\bigl(1.5,\; 1.2 + 0.07 \cdot H\bigr) \text{ (mét)}$$
3. **Ước tính Đường kính ngang ngực ($\text{DBH}$, cm) và Sinh khối khô trên mặt đất ($\text{AGB}$, kg):**
   - **Đường kính ngang ngực ước tính từ LiDAR (*Jucker et al., 2017*):**
     $$\text{DBH}_i = 0.557 \cdot (H_i \times CD_i)^{0.809}$$
   - **Chế độ `conifer` (Rừng lá kim / Hỗn giao ôn đới — *Jucker et al., 2017*):**
     $$\text{AGB}_i = 0.109 \cdot (H_i \times CD_i)^{1.790} \cdot \left(\frac{\rho}{0.45}\right)$$
   - **Chế độ `tropical` (Rừng lá rộng nhiệt đới Việt Nam — *Chave et al., 2014*):**
     $$\text{AGB}_i = 0.0673 \cdot \bigl(\rho \cdot \text{DBH}_i^2 \cdot H_i\bigr)^{0.976}$$
     trong đó $H_i$ là chiều cao cây (m), $CD_i = 2\sqrt{CA_i/\pi}$ là đường kính tán (m), và $\rho$ là tỷ trọng gỗ khô ($\text{g/cm}^3$, mặc định $\rho = 0.45$ cho `conifer` và $\rho = 0.60$ cho `tropical`).
   - **Ước tính đối chiếu cấp ô lưới ABA ($10\text{ m} \times 10\text{ m}$):**
     Với mỗi ô lưới thứ $k$, tính chiều cao trung bình tán $\text{MCH}_k$, phân vị $H_{95, k}$ và tỷ lệ che phủ tán $\text{CC}_k \in [0, 1]$ (tỷ lệ điểm có $Z_{\text{norm}} > 2.0\text{ m}$), mật độ sinh khối mô hình hóa theo hồi quy cấu trúc tán chuẩn Asner & Mascaro (2014):
     $$\text{AGB}_{\text{ABA}, k}\text{ (tấn/ha)} = 1.45 \cdot \text{CC}_k \cdot H_{95, k}^{1.65} \cdot \left(\frac{\rho}{0.50}\right)$$
4. **Quy đổi Trữ lượng Carbon & $\text{CO}_2$ hấp thụ tương đương (Chuẩn IPCC):**
   $$C_i = 0.47 \times \text{AGB}_i, \qquad \text{CO}_{2\text{e}, i} = \frac{44}{12} \times C_i \approx 3.6667 \times C_i$$

---

## 3. Cấu Trúc Thư Mục & Danh Mục Tệp Cần Xây Dựng (Proposed Changes)

```text
C:\Users\Admin\.gemini\antigravity\scratch\forest-lidar-gis3d/
├── README.md
├── backend/
│   ├── requirements.txt
│   ├── data/
│   │   ├── raw/                          # Chứa MixedConifer.laz, Megaplot.laz & file upload
│   │   └── processed/                    # Chứa cache JSON & các file xuất .tif, .geojson, .csv
│   ├── scripts/
│   │   └── download_sample_lidar.py      # Tải tự động 2 dataset mẫu chuẩn
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py                       # FastAPI Server (port 8000) & REST Endpoints
│   │   ├── config.py                     # Đường dẫn thư mục, hằng số mặc định & danh mục dataset
│   │   ├── schemas.py                    # Pydantic Models khớp cứng 1:1 với TypeScript Frontend
│   │   └── pipeline/
│   │       ├── __init__.py
│   │       ├── lidar_io.py               # Đọc .las/.laz, SOR filter, chuẩn hóa gốc cục bộ & Ground check
│   │       ├── surface_models.py         # Nội suy DTM, Pit-free DSM, CHM & tính Z_norm
│   │       ├── tree_segmentation.py      # Variable-Window Maxima + Watershed tách cá thể cây
│   │       ├── lod_builder.py            # Sinh hình học LOD0, LOD1, LOD2, LOD3 (có fallback QhullError)
│   │       ├── biomass_estimator.py      # Tính DBH, AGB, Carbon cấp cây & lưới ABA 10x10m
│   │       ├── gis_exporter.py           # Xuất chuẩn GeoTIFF (.tif), GeoJSON (.geojson), CSV
│   │       └── orchestrator.py           # Điều phối toàn bộ pipeline & cơ chế đọc/ghi cache theo tham số
│   └── tests/
│       └── test_pipeline.py              # Bộ kiểm thử tự động toàn diện (pytest)
└── frontend/
    ├── package.json
    ├── tsconfig.json
    ├── vite.config.ts                    # Cấu hình Vite port 5173 + proxy '/api' -> 'http://127.0.0.1:8000'
    ├── index.html
    └── src/
        ├── main.tsx
        ├── index.css                     # Giao diện Scientific GIS Dark/Slate Theme hiện đại, rõ nét
        ├── App.tsx                       # Bố cục chính 3 vùng: Control Sidebar + 3D/2D Viewport + Analytics Drawer
        ├── types/gis3d.ts                # Kiểu dữ liệu TypeScript khớp chính xác với schemas.py
        ├── services/api.ts               # Các hàm gọi API xử lý, upload file & tải file GIS
        ├── three/
        │   ├── ForestSceneManager.ts     # WebGL2 Scene (Z-up chuẩn GIS!), Camera, OrbitControls, Clipping Plane
        │   ├── PointCloudLayer.ts        # BufferGeometry + 5 chế độ bảng màu (Z, CHM, Class, Intensity, TreeID)
        │   ├── SurfaceMeshLayer.ts       # Lưới 3D DTM (kèm đường đồng mức) & DSM/CHM (Solid / Semi-transparent / Wireframe)
        │   └── TreeLodLayer.ts           # THREE.LOD 4 mức (Auto & Manual Lock) + Raycasting chọn cây + Triangle/FPS HUD
        └── components/
            ├── ControlPanel.tsx          # Chọn dataset, upload .las/.laz, tham số xử lý, bật/tắt lớp, cắt lát 3D, chọn LOD
            ├── LodTelemetryHud.tsx       # HUD nổi hiển thị FPS, tổng số Triangles, phân bố cây theo LOD0..LOD3, tọa độ XYZ
            ├── Map2DPanel.tsx            # Bản đồ 2D Canvas sắc nét hiển thị CHM / Biomass Heatmap + ranh tán + Frustum Camera 3D
            ├── TreeInspectorCard.tsx     # Panel nổi khi click vào cây 3D (hiển thị thông số hình thái & sinh khối cây đó)
            └── BiomassDashboard.tsx      # KPI Cards + Biểu đồ Histogram chiều cao + Scatter H-AGB + Nút tải .tif/.geojson/.csv
```

---

## 4. Hợp Đồng Kỹ Thuật Cứng (Hard Technical Contracts Cho Thực Thi Dài Hơi)

> [!IMPORTANT]
> Toàn bộ 5 hợp đồng kỹ thuật dưới đây là **quy chuẩn bắt buộc** khi cài đặt các file Backend và Frontend để đảm bảo tích hợp đầu-cuối trơn tru ngay từ lần đầu, không xảy ra lệch hệ trục tọa độ, tràn bộ nhớ trình duyệt hay lỗi kiểu dữ liệu.

### 4.1. Hợp đồng Hệ trục tọa độ 3D thống nhất (`Z-Up` xuyên suốt Backend ↔ Three.js ↔ Map 2D)
- **Tại Backend (`lidar_io.py`):**
  - Tránh sai số dấu phẩy động 32-bit trên GPU bằng cách tịnh tiến toàn bộ tọa độ $(X, Y, Z)$ về tâm khu vực cục bộ:
    $$x = X - X_{\text{center}}, \qquad y = Y - Y_{\text{center}}, \qquad z = Z - Z_{\text{dtm\_min}}$$
  - Lưu gốc tọa độ thực vào `origin_utm = { "x_center": float, "y_center": float, "z_base": float, "epsg": str }` để khi xuất GeoTIFF/GeoJSON cộng trả lại đúng vị trí địa lý thực, và hiển thị tọa độ UTM thực trên HUD khi rê chuột.
- **Tại Frontend (`ForestSceneManager.ts`):**
  - Thiết lập ngay đầu hàm khởi tạo trước khi tạo Camera và Controls:
    ```typescript
    THREE.Object3D.DEFAULT_UP.set(0, 0, 1);
    camera.up.set(0, 0, 1);
    ```
  - Giữ nguyên hệ tọa độ chuẩn GIS: **`X` = Đông (East), `Y` = Bắc (North), `Z` = Độ cao (Elevation)**. Tuyệt đối **không** tráo trục $(Y \leftrightarrow Z)$ lẻ tẻ trong từng layer. Nhờ đó Point Cloud, mặt lưới DTM/DSM, 4 mức cây `LOD0–LOD3`, mặt phẳng cắt lát và bản đồ 2D khớp nhau tuyệt đối từng centimet.

### 4.2. Nguồn dữ liệu mẫu đã xác thực & Ngân sách truyền tải WebGL
- Script `backend/scripts/download_sample_lidar.py` tải trực tiếp 2 tệp chuẩn sau (đã kiểm tra phản hồi `HTTP 200 OK`):
  - `mixed_conifer`: `https://raw.githubusercontent.com/r-lidar/lidR/master/inst/extdata/MixedConifer.laz` (~267 KB)
  - `megaplot`: `https://raw.githubusercontent.com/r-lidar/lidR/master/inst/extdata/Megaplot.laz` (~370 KB)
- **Tách biệt dữ liệu tính toán và dữ liệu hiển thị:**
  - Mọi phép tính `DTM`, `DSM`, `CHM`, tách cây Watershed và sinh khối chạy trên **100% toàn bộ điểm sạch**.
  - Mảng `point_cloud` gửi trong JSON sang trình duyệt được lấy mẫu ngẫu nhiên phân tầng cố định `rng = np.random.default_rng(42)` nếu tổng điểm vượt quá `max_render_points` (mặc định `80_000` điểm), làm tròn 2 chữ số thập phân để kích thước gói JSON luôn gọn nhẹ ($< 6\text{ MB}$), tải tức thì.

### 4.3. Hợp đồng API Endpoints & Cấu trúc JSON (`schemas.py` ↔ `types/gis3d.ts`)

1. `GET /api/health` → `{ "status": "ok" }`
2. `GET /api/datasets` → Trả về danh sách `DatasetInfo[]`:
   ```json
   [
     {
       "id": "mixed_conifer",
       "name": "Mixed Conifer Forest (Benchmark)",
       "description": "Rừng lá kim hỗn giao với cấu trúc tán tách biệt rõ nét",
       "filename": "MixedConifer.laz",
       "file_size_kb": 266.6
     }
   ]
   ```
3. `POST /api/process` → Nhận `ProcessRequest`:
   ```typescript
   export interface ProcessRequest {
     dataset_id: string;
     grid_res: number;          // mặc định 0.5 (mét), cho phép 0.25 - 2.0
     min_tree_height: number;   // mặc định 2.0 (mét)
     biome: 'conifer' | 'tropical';
     wood_density: number;      // mặc định 0.45 (conifer) hoặc 0.60 (tropical)
     max_render_points: number; // mặc định 80000
     force_recompute: boolean;  // mặc định false (ưu tiên đọc cache theo hash tham số)
   }
   ```
   Trả về `SceneBundleResponse` với đúng tên trường sau:
   ```typescript
   export interface SceneBundleResponse {
     metadata: {
       dataset_id: string;
       dataset_name: string;
       origin_utm: { x_center: number; y_center: number; z_base: number; epsg: string };
       bounds_local: { x_min: number; x_max: number; y_min: number; y_max: number; z_min: number; z_max: number };
       point_count_raw: number;
       point_count_clean: number;
       point_count_render: number;
       area_ha: number;
       processing_time_ms: number;
       params: ProcessRequest;
     };
     stand_summary: {
       tree_count: number;
       stem_density_per_ha: number;
       mean_height_m: number;
       max_height_m: number;
       loreys_height_m: number;
       mean_dbh_cm: number;
       canopy_cover_pct: number;
       total_agb_kg: number;
       agb_ton_per_ha: number;
       aba_agb_ton_per_ha: number;
       total_carbon_ton: number;
       carbon_ton_per_ha: number;
       total_co2e_ton: number;
     };
     surfaces: {
       nx: number;               // số cột theo trục X
       ny: number;               // số hàng theo trục Y
       grid_res: number;
       x_min: number;            // tọa độ local góc dưới-trái
       y_min: number;
       dtm: number[];            // mảng phẳng độ dài ny * nx (row-major: iy * nx + ix)
       dsm: number[];            // mảng phẳng độ dài ny * nx
       chm: number[];            // mảng phẳng độ dài ny * nx
     };
     point_cloud: {
       count: number;
       positions: number[];      // phẳng [x0, y0, z0, x1, y1, z1, ...] độ dài count * 3
       z_norm: number[];         // độ dài count
       classification: number[]; // độ dài count (2=Ground, 3/4/5=Veg)
       intensity: number[];      // chuẩn hóa [0..1], độ dài count
       tree_ids: number[];       // độ dài count (-1 nếu mặt đất / không thuộc cây)
     };
     trees: TreeFeature[];
     biomass_grid: {
       cell_size: number;        // 10.0 mét
       nx: number;
       ny: number;
       x_min: number;
       y_min: number;
       cells: Array<{
         ix: number;
         iy: number;
         x_center: number;
         y_center: number;
         agb_ton_ha: number;
         chm_p95: number;
         canopy_cover_pct: number;
         tree_count: number;
       }>;
     };
     exports: {
       dtm_tif: string;
       dsm_tif: string;
       chm_tif: string;
       trees_geojson: string;
       biomass_grid_geojson: string;
       inventory_csv: string;
     };
   }

   export interface TreeFeature {
     tree_id: number;
     x: number;                  // tọa độ local gốc/đỉnh cây
     y: number;
     z_base: number;             // độ cao mặt đất DTM tại gốc cây (local Z)
     top_z: number;              // z_base + height_m
     height_m: number;
     crown_base_m: number;       // chiều cao bắt đầu vòm tán tính từ mặt đất
     crown_area_m2: number;
     crown_diameter_m: number;
     crown_volume_m3: number;
     dbh_cm: number;
     agb_kg: number;
     carbon_kg: number;
     co2e_kg: number;
     point_count: number;
     lod: {
       lod0_polygon: Array<[number, number]>; // danh sách đỉnh [x, y] đa giác ranh tán (ngược chiều kim đồng hồ)
       lod2_params: {
         trunk_radius: number;
         crown_base_m: number;
         crown_radius: number;
         crown_shape: 'cone' | 'ellipsoid';
       };
       lod3_mesh: {
         vertices: number[];     // phẳng [x0, y0, z0, ...] trong hệ tọa độ TƯƠNG ĐỐI so với gốc cây (x, y, z_base)
         faces: number[];        // phẳng [i0, i1, i2, ...] các chỉ số tam giác hướng pháp tuyến ra ngoài
       };
     };
   }
   ```
4. `POST /api/upload` → Upload tệp `.las` hoặc `.laz` (`multipart/form-data`), lưu vào `backend/data/raw/`, trả về `DatasetInfo` vừa tạo.
5. `GET /api/exports/{dataset_id}/{filename}` → Trả về `FileResponse` tải tệp `.tif`, `.geojson`, `.csv`.

### 4.4. Quy tắc Phòng vệ Lỗi biên (Fault-Tolerance Guards)
1. **Chống `NaN` / `Inf` tuyệt đối trong nội suy bề mặt (`surface_models.py`):**
   - Nội suy `DTM` bằng `scipy.interpolate.LinearNDInterpolator` trên các điểm mặt đất; những ô rìa nằm ngoài bao lồi (`NaN`) bắt buộc điền tiếp bằng `scipy.interpolate.NearestNDInterpolator` để ma trận `dtm`, `dsm`, `chm` không có bất kỳ phần tử `NaN` nào.
   - Mọi giá trị số thực trước khi đưa vào `SceneBundleResponse` phải đi qua `np.nan_to_num()`.
2. **Dự phòng phân loại mặt đất tự động (`lidar_io.py`):**
   - Nếu tệp `.las`/`.laz` tải lên có ít hơn $1\%$ số điểm mang `classification == 2`, tự động chạy thuật toán *Progressive Grid Minimum Filter* (chia lưới $3\text{ m} \times 3\text{ m}$ lấy điểm thấp nhất mỗi ô, làm mượt cực tiểu và gán mọi điểm cách mặt cực tiểu $\le 0.35\text{ m}$ thành `Class 2`, các điểm cao hơn thành `Class 5`).
3. **Dự phòng suy biến hình học `QhullError` ở `LOD3` (`lod_builder.py`):**
   - Khi dựng `ConvexHull` 3D cho cụm điểm vòm tán của một cây: nếu cây có $< 8$ điểm vòm tán hoặc `scipy.spatial.ConvexHull` ném `QhullError` (điểm đồng phẳng), tự động chuyển sang hàm tạo lưới đa diện **Subdivided Octahedron / Icosahedron 32 mặt** co giãn theo bán kính tán và chiều dài tán của cây đó; đồng thời giới hạn số đỉnh đầu vào của `ConvexHull` tối đa `120` điểm đại diện để mỗi cây `LOD3` có khoảng `60 – 180` mặt tam giác (vừa sắc nét bất đối xứng vừa siêu mượt).
   - Kiểm tra hướng vector pháp tuyến (`normal`) của mọi mặt tam giác `lod3_mesh` hướng ra ngoài tâm vòm tán để ánh sáng 3D không bị mảng đen mặt trái.
4. **Dự phòng thiếu thông tin Hệ quy chiếu CRS khi xuất GeoTIFF (`gis_exporter.py`):**
   - Thử đọc CRS từ VLRs của header `laspy` (`las.header.parse_crs()`). Nếu tệp mẫu thiếu CRS hoặc không phân giải được sang `rasterio.crs.CRS`, gán mặc định `CRS.from_epsg(32610)` (UTM Zone 10N, đơn vị mét) để tệp `.tif` và `.geojson` luôn mở hợp lệ trong QGIS mà không lỗi thiếu hệ quy chiếu.
5. **Giải phóng bộ nhớ VRAM Three.js (`ForestSceneManager.ts`):**
   - Trước khi nạp cảnh mới khi đổi dataset hoặc chạy lại tham số, gọi đệ quy `.geometry.dispose()` và `.material.dispose()` trên toàn bộ đối tượng con của nhóm Point Cloud, Surface và Tree LOD.

---

## 5. Lộ Trình Thực Thi Tự Động 6 Chặng (Execution Checklist & Verification Gates)

Khi thực thi kế hoạch này (đặc biệt phù hợp với **Gemini 4 Hydrogen High/Xhigh** chạy liên tục), thực hiện tuần tự từng Phase và **bắt buộc vượt qua Gate kiểm tra của Phase đó trước khi sang Phase kế tiếp**:

- **Phase 1 — Khởi tạo Cấu trúc Dự án, Môi trường Python & Dữ liệu LiDAR mẫu:**
  - Tạo thư mục `C:\Users\Admin\.gemini\antigravity\scratch\forest-lidar-gis3d`.
  - Tạo `backend/requirements.txt` (`fastapi`, `uvicorn[standard]`, `python-multipart`, `laspy[lazrs]`, `numpy`, `scipy`, `scikit-image`, `shapely`, `rasterio`, `pytest`, `httpx`), tạo môi trường ảo `backend/.venv` và cài đặt trọn bộ thư viện.
  - Viết `backend/scripts/download_sample_lidar.py` và tải 2 file `MixedConifer.laz`, `Megaplot.laz`.
  - **Gate 1:** Chạy lệnh Python đọc thử cả 2 file `.laz` bằng `laspy.read()`, xác nhận in ra tổng số điểm $> 40{,}000$ điểm và mã thoát `0`.

- **Phase 2 — Cài đặt Nhân Xử lý LiDAR, Mô hình Bề mặt, Tách cây, LOD & Sinh khối:**
  - Viết hoàn chỉnh `config.py`, `schemas.py`, `lidar_io.py`, `surface_models.py`, `tree_segmentation.py`, `lod_builder.py`, `biomass_estimator.py`, `gis_exporter.py`, `orchestrator.py`.
  - **Gate 2:** Viết bộ test `backend/tests/test_pipeline.py` kiểm tra toàn bộ ràng buộc:
    1. Không có `NaN`/`Inf` trong `dtm`, `dsm`, `chm`, `z_norm`.
    2. `chm >= 0` và `dsm >= dtm - 1e-5` tại mọi ô lưới.
    3. Tách được $> 50$ cá thể cây trên `MixedConifer.laz` với chiều cao hợp lý ($2\text{ m} \le H \le 50\text{ m}$).
    4. Hình học 4 mức LOD hợp lệ và số tam giác trung bình tăng dần nghiêm ngặt: $\text{Triangles}(\text{LOD0}) < \text{Triangles}(\text{LOD1}) < \text{Triangles}(\text{LOD2}) < \text{Triangles}(\text{LOD3})$.
    5. Tính sinh khối ở cả chế độ `conifer` lẫn `tropical` đều cho giá trị dương hợp lý; file `.tif`, `.geojson`, `.csv` tồn tại trên đĩa và đọc lại thành công bằng `rasterio.open()` / `json.loads()`.
    - Chạy `pytest tests/test_pipeline.py -v` đạt **100% PASSED**.

- **Phase 3 — Xây dựng FastAPI Backend & Kiểm thử REST Endpoints:**
  - Viết `backend/app/main.py` bật `CORSMiddleware`, tích hợp toàn bộ 5 endpoints (`/api/health`, `/api/datasets`, `/api/process`, `/api/upload`, `/api/exports/{dataset_id}/{filename}`).
  - **Gate 3:** Mở rộng test dùng `fastapi.testclient.TestClient` gọi thực tế `/api/datasets`, `/api/process` (cho cả `mixed_conifer` và `megaplot`), `/api/upload` và `/api/exports/...`, xác nhận `status_code == 200`, `json.dumps()` không lỗi `NaN` và chạy lại `pytest -v` **100% PASSED**.

- **Phase 4 — Khởi tạo Frontend & Xây dựng Nhân đồ họa WebGIS 3D (Three.js):**
  - Khởi tạo dự án React + TypeScript + Vite tại `frontend/`, cài `three`, `@types/three`, `recharts`, `lucide-react`.
  - Viết `types/gis3d.ts`, `services/api.ts`, `ForestSceneManager.ts` (chuẩn `Z-up`, lưới tọa độ mét, kim chỉ Bắc, ánh sáng bóng đổ, thanh trượt mặt phẳng cắt dọc **3D Cross-Section Clipping Plane**, nút chụp ảnh khung hình 3D), `PointCloudLayer.ts` (5 chế độ màu + tùy chỉnh kích thước điểm), `SurfaceMeshLayer.ts` (bật/tắt DTM, DSM/CHM bán trong suốt, Wireframe TIN, đường đồng mức), `TreeLodLayer.ts` (`THREE.LOD` 4 mức với chế độ `Auto` theo khoảng cách camera và `Manual Lock` từng mức `LOD0..LOD3`, highlight cây khi click chuột, đếm chính xác tổng số tam giác đang active và FPS).
  - **Gate 4:** Chạy `npx tsc --noEmit` đạt **0 lỗi biên dịch TypeScript**.

- **Phase 5 — Xây dựng Giao diện Điều khiển, Bản đồ GIS 2D đồng bộ & Bảng Phân tích Sinh khối:**
  - Viết `ControlPanel.tsx`, `LodTelemetryHud.tsx`, `Map2DPanel.tsx` (Canvas 2D sắc nét hiển thị lớp nền CHM hoặc Bản đồ nhiệt Sinh khối `biomass_grid` tấn/ha + đa giác tán `LOD0` + hình nón góc nhìn Frustum của Camera 3D đồng bộ trực tiếp, click vào bản đồ 2D để di chuyển Camera 3D tới vị trí đó), `TreeInspectorCard.tsx`, `BiomassDashboard.tsx` (thẻ KPI tổng hợp + biểu đồ phân bố cấp chiều cao + biểu đồ tương quan $H - \text{AGB}$ bằng `Recharts` + các nút tải trực tiếp `.tif`, `.geojson`, `.csv`) và ghép nối hoàn chỉnh trong `App.tsx` + `index.css` + `README.md`.
  - **Gate 5:** Chạy `npm run build` thành công **100% không lỗi**.

- **Phase 6 — Kiểm định Thực tế Trên Trình duyệt (End-to-End Browser Verification) & Xuất `walkthrough.md`:**
  - Khởi chạy đồng thời Backend (`uvicorn app.main:app --port 8000`) và Frontend (`npm run dev -- --port 5173`).
  - Dùng Browser Subagent mở `http://localhost:5173`, thực hiện kiểm tra trực quan từng chức năng:
    1. Kiểm tra cảnh 3D hiển thị đầy đủ đám mây điểm, bề mặt địa hình DTM và rừng cây 3D không có lỗi Console.
    2. Lần lượt bấm khóa từng mức `LOD0`, `LOD1`, `LOD2`, `LOD3` và `Auto`, xác nhận hình học cây thay đổi rõ rệt và chỉ số **Triangles** trên HUD tăng đúng từ thấp lên cao.
    3. Bật mặt phủ tán DSM/CHM và kéo thanh trượt mặt cắt dọc 3D (*Cross-Section*), chuyển đổi bộ dữ liệu sang `Megaplot` và kiểm tra chế độ sinh khối `tropical` vs `conifer`.
    4. Click chọn một cây trên cảnh 3D để kiểm tra thẻ thông số sinh khối cá thể và biểu đồ thống kê bên dưới.
  - Sửa triệt để mọi lỗi phát sinh nếu có, sau đó tổng hợp kết quả kiểm thử cùng ảnh chụp màn hình vào tài liệu `walkthrough.md`.

---

## 6. Bảng Mô Tả Chi Tiết Kiến Trúc & Mã Nguồn (Dùng Cho Báo Cáo Đồ Án)

Phần dưới đây được trình bày theo chuẩn báo cáo kỹ thuật để bạn đưa trực tiếp vào chương **Thiết kế & Cài đặt hệ thống** (hoặc xuất sang PDF sau khi rà soát).

### 6.1. Bảng tổng quan phân hệ và danh mục tệp mã nguồn

| STT | Phân hệ | Tệp mã nguồn | Thư viện / Công nghệ chính | Chức năng & Vai trò trong hệ thống GIS 3D |
| :---: | :--- | :--- | :--- | :--- |
| 1 | **Thu thập dữ liệu** | `backend/scripts/download_sample_lidar.py` | `urllib`, `pathlib` | Tải tự động và kiểm tra bộ dữ liệu LiDAR chuẩn quốc tế (`MixedConifer.laz`, `Megaplot.laz`) về thư mục dữ liệu thô. |
| 2 | **Đọc & Tiền xử lý Point Cloud** | `backend/app/pipeline/lidar_io.py` | `laspy[lazrs]`, `numpy`, `scipy.spatial.cKDTree` | Giải nén dữ liệu `.las`/`.laz` chuẩn ASPRS; đọc tọa độ $(X,Y,Z)$, cường độ phản xạ, phân lớp; khử nhiễu ngoại lai thống kê (SOR), chuẩn hóa gốc cục bộ và đảm bảo lớp điểm mặt đất (Class 2). |
| 3 | **Mô hình hóa bề mặt 3D** | `backend/app/pipeline/surface_models.py` | `scipy.spatial.Delaunay`, `scipy.interpolate`, `scipy.ndimage` | Nội suy lưới địa hình số **DTM** bằng tam giác đạc TIN, nội suy bề mặt đỉnh tán **DSM** khử hố (*pit-free*), tính **CHM** và chuẩn hóa độ cao điểm $Z_{\text{norm}}$. |
| 4 | **Phân đoạn cá thể cây (ITD)** | `backend/app/pipeline/tree_segmentation.py` | `scikit-image` (`watershed`), `scipy.ndimage`, `shapely` | Dò tìm đỉnh ngọn cây bằng bộ lọc cửa sổ biến thiên theo chiều cao; phân vùng vòm tán từng cây bằng thuật toán *Marker-Controlled Watershed*; trích xuất đa giác ranh tán và gán nhãn điểm 3D theo từng cây. |
| 5 | **Xây dựng đa mức chi tiết (LOD)** | `backend/app/pipeline/lod_builder.py` | `numpy`, `shapely`, `scipy.spatial.ConvexHull` | Chuyển đổi thông số hình thái và cụm điểm từng cây thành 4 mức biểu diễn hình học chuẩn CityGML: `LOD0` (ranh tán 2.5D), `LOD1` (khối trụ đùn), `LOD2` (thân + tán tham số), `LOD3` (vỏ lồi 3D bám sát điểm LiDAR). |
| 6 | **Ước tính Sinh khối & Carbon** | `backend/app/pipeline/biomass_estimator.py` | `numpy` | Tính đường kính ngang ngực ($\text{DBH}$), sinh khối trên mặt đất ($\text{AGB}$), trữ lượng Carbon và $\text{CO}_2\text{e}$ theo cấp cá thể cây (*Jucker 2017*, *Chave 2014*) và theo ô lưới chuẩn (*Area-Based Approach*). |
| 7 | **Xuất chuẩn dữ liệu GIS** | `backend/app/pipeline/gis_exporter.py` | `rasterio`, `json`, `csv` | Xuất các raster `DTM.tif`, `DSM.tif`, `CHM.tif` (GeoTIFF), lớp vector tán cây và lưới sinh khối chuẩn `GeoJSON` cùng bảng kiểm kê lâm nghiệp `CSV` tương thích QGIS / ArcGIS. |
| 8 | **Điều phối & REST API** | `backend/app/pipeline/orchestrator.py`, `backend/app/main.py` | `FastAPI`, `Pydantic` | Cung cấp các endpoint xử lý dữ liệu, nhận file `.las`/`.laz` tải lên, lưu cache kết quả và truyền gói dữ liệu không gian 3D sang trình duyệt. |
| 9 | **Nhân đồ họa WebGIS 3D** | `frontend/src/three/ForestSceneManager.ts` | `Three.js` (WebGL2), `OrbitControls` | Khởi tạo không gian 3D chuẩn `Z-up` (mét), ánh sáng mặt trời – đổ bóng, lưới tọa độ UTM, mặt phẳng cắt lát dọc (*Cross-section Clipping*) và vòng lặp dựng hình. |
| 10 | **Lớp hiển thị Point Cloud & Surface** | `frontend/src/three/PointCloudLayer.ts`, `SurfaceMeshLayer.ts` | `Three.js` (`BufferGeometry`, `PointsMaterial`, `MeshStandardMaterial`) | Hiển thị đám mây điểm đa bảng màu (theo $Z$, $\text{CHM}$, phân lớp ASPRS, cường độ, mã cây) và mô hình bề mặt 3D `DTM` / `DSM` (dạng khối đặc, bán trong suốt hoặc lưới tam giác TIN). |
| 11 | **Quản lý LOD & Tương tác cây** | `frontend/src/three/TreeLodLayer.ts` | `Three.js` (`THREE.LOD`, `Raycaster`) | Điều khiển chuyển mức tự động `LOD0–LOD3` theo khoảng cách camera hoặc khóa mức thủ công; đo đếm tổng số tam giác & FPS; bắt sự kiện click chuột chọn cây trong không gian 3D. |
| 12 | **Giao diện Bản đồ 2D & Thống kê** | `frontend/src/components/*.tsx` | `React`, `TypeScript`, `Canvas 2D`, `Recharts` | Hiển thị bảng điều khiển tham số, bản đồ 2D CHM/Sinh khối đồng bộ góc nhìn camera 3D, thẻ tra cứu thông số từng cây và biểu đồ phân tích trữ lượng rừng. |

---

### 6.2. Bảng đặc tả chi tiết các hàm xử lý cốt lõi (Core Functions Specification)

| STT | Tên hàm & Tệp chứa | Đầu vào (`Input`) | Thuật toán & Xử lý cốt lõi | Đầu ra (`Output`) | Ý nghĩa thực tiễn trong bài toán |
| :---: | :--- | :--- | :--- | :--- | :--- |
| 1 | `load_and_clean_lidar()` (`lidar_io.py`) | Đường dẫn file `.las`/`.laz`, hệ số lọc nhiễu `sor_k`, `sor_std` | Đọc mảng tọa độ 3D, dựng cây không gian `cKDTree` tính khoảng cách trung bình tới $k$ lân cận để loại bỏ điểm nhiễu trên không/ngầm; tịnh tiến về gốc cục bộ giữ nguyên tham chiếu `origin_utm`. | Đối tượng `CleanedPointCloud` gồm mảng `xyz`, `intensity`, `classification`, `crs_epsg`, `origin_utm`. | Đảm bảo đám mây điểm sạch nhiễu, tránh gai nhọn giả khi dựng DSM và chống rung giật dấu phẩy động trên WebGL. |
| 2 | `ensure_ground_classification()` (`lidar_io.py`) | Mảng `xyz`, mảng `classification` | Kiểm tra tỷ lệ điểm mặt đất ASPRS (`Class == 2`). Nếu dữ liệu thô chưa phân loại, áp dụng bộ lọc cực tiểu lưới đa tỷ lệ kết hợp ngưỡng độ cao $+0.35\text{ m}$ để tách điểm mặt đất. | Mảng `classification` cập nhật đầy đủ điểm mặt đất (`Class 2`) và thực vật (`Class 3, 4, 5`). | Cho phép xử lý cả dữ liệu chuẩn quốc tế lẫn file quét UAV/LiDAR thô do người dùng tự tải lên. |
| 3 | `build_dtm_dsm_chm()` (`surface_models.py`) | Điểm mặt đất, toàn bộ điểm sạch, độ phân giải ô lưới `grid_res` (m) | Nội suy tuyến tính trên lưới tam giác Delaunay (TIN) kết hợp điền biên `NearestNDInterpolator` tạo **DTM**; lấy cực đại $Z$ từng ô kết hợp lọc trung vị khử hố (*pit-free*) tạo **DSM**; tính $\text{CHM} = \max(0, \text{DSM}-\text{DTM})$ và nội suy $Z_{\text{norm}}$. | Ma trận 2D `dtm`, `dsm`, `chm` và mảng `z_norm` của toàn bộ điểm sạch. | Tách biệt hoàn toàn độ cao địa hình đồi núi khỏi chiều cao thực sự của tán rừng. |
| 4 | `segment_individual_trees()` (`tree_segmentation.py`) | Ma trận `chm`, độ phân giải `grid_res`, ngưỡng chiều cao tối thiểu `min_tree_h` | Làm mượt Gaussian nhẹ trên CHM; tìm cực đại cục bộ với bán kính cửa sổ thích nghi $w(H) = 1.2 + 0.07H$; dùng các đỉnh làm hạt giống chạy thuật toán **Watershed** trên `-CHM` trong vùng mặt nạ $\text{CHM} \ge H_{\min}$. | Bản đồ nhãn `labels_2d`, danh sách cá thể cây (`tree_id`, tọa độ ngọn, chiều cao $H$, diện tích tán $CA$, đường kính tán $CD$, thể tích tán $CV$) và mảng `point_tree_id`. | Chuyển đổi đám mây điểm rời rạc thành đối tượng cây đơn lẻ phục vụ kiểm kê rừng tự động. |
| 5 | `generate_tree_lods()` (`lod_builder.py`) | Danh sách cây đã tách, cụm điểm 3D từng cây, lưới `dtm` | Với mỗi cây $i$: trích xuất đa giác biên tán 2.5D (`LOD0`); tham số lăng trụ đùn (`LOD1`); tham số thân trụ + tán nón/ellipsoid (`LOD2`); tính bao lồi 3D `ConvexHull` trên điểm vòm tán kèm cơ chế dự phòng đa diện khi ít điểm (`LOD3`). | Cấu trúc hình học 4 cấp `lod0_polygon`, `lod2_params`, `lod3_mesh` cho mọi cá thể cây. | Tối ưu hiển thị GIS 3D quy mô lớn: giữ FPS cao khi nhìn toàn cảnh nhưng vẫn tái hiện đúng hình thái tán bất đối xứng khi zoom cận cảnh. |
| 6 | `estimate_forest_biomass()` (`biomass_estimator.py`) | Danh sách thông số hình thái cây, đám mây điểm `z_norm`, chế độ `biome`, `wood_density` | Áp dụng phương trình *Jucker et al. (2017)* và *Chave et al. (2014)* tính $\text{DBH}_i$, $\text{AGB}_i$, $C_i$, $\text{CO}_{2\text{e}, i}$; đồng thời chia lưới $10\text{ m} \times 10\text{ m}$ tính $H_{95}$, độ che phủ tán $\text{CC}$ lập bản đồ mật độ sinh khối ABA (tấn/ha). | Chỉ số sinh khối từng cây, lưới mật độ `biomass_grid` và đối tượng tổng hợp `StandSummary`. | Cung cấp số liệu định lượng phục vụ quản lý tài nguyên rừng và kiểm kê trữ lượng Carbon. |
| 7 | `export_gis_artifacts()` (`gis_exporter.py`) | Các ma trận bề mặt, danh sách cây, lưới sinh khối, `origin_utm` | Ghi tệp GeoTIFF có gắn `Affine` transform và `CRS` với `rasterio`; xuất `FeatureCollection` chuẩn GeoJSON cho ranh giới tán cây và ô lưới sinh khối; xuất bảng kiểm kê `CSV`. | Đường dẫn tải các tệp `.tif`, `.geojson`, `.csv`. | Đảm bảo khả năng liên thông dữ liệu chuẩn mở với các phần mềm GIS chuyên dụng (QGIS, ArcGIS Pro). |
| 8 | `TreeLodLayer.updateLodState()` (`TreeLodLayer.ts`) | Vị trí Camera 3D, chế độ `lodMode` (`auto` hoặc `0..3`) | Duyệt danh sách đối tượng `THREE.LOD`: tự động chọn cấp theo khoảng cách Euclidean tới Camera hoặc khóa cứng cấp chỉ định, đồng thời cộng dồn chính xác tổng số tam giác đang vẽ trên GPU. | Cảnh 3D đã cập nhật hình học cùng gói đo lường thời gian thực (`lodCounts`, `activeTriangles`, `fps`). | Chứng minh trực quan hiệu quả giảm tải phần cứng của kỹ thuật LOD ngay trên màn hình trình diễn. |

---

### 6.3. Bảng đối chiếu 4 cấp độ chi tiết LOD trong hệ thống

| Cấp độ | Chuẩn tham chiếu CityGML | Biểu diễn hình học 3D trong hệ thống | Ngưỡng khoảng cách Camera (Mặc định) | Độ phức tạp hình học (Tam giác / cây) | Ứng dụng trong quản lý & trực quan hóa rừng |
| :---: | :--- | :--- | :---: | :---: | :--- |
| **LOD0** | *Planar / 2.5D Footprint* | Đa giác đường bao hình chiếu tán cây đặt khớp trên cao độ mặt đất DTM + điểm đánh dấu tâm cây. | $> 220\text{ m}$ | ~6 – 16 | Quan sát tổng thể ranh giới che phủ tán, mật độ phân bố không gian trên diện rộng. |
| **LOD1** | *Extruded Block / Prism Model* | Khối lăng trụ đứng đùn từ đa giác ranh tán lên độ cao cực đại $H_i$ của cây. | $120\text{ m} - 220\text{ m}$ | ~24 – 48 | Phân tích nhanh thể tích không gian chiếm chỗ, độ nhấp nhô tầng tán với chi phí đồ họa tối thiểu. |
| **LOD2** | *Parametric Prototype Model* | Mô hình phân tách rõ **thân cây hình trụ** (bán kính tỉ lệ với $\text{DBH}$) và **vòm tán chuẩn hóa** (hình nón/ellipsoid theo $H_i, CD_i$). | $55\text{ m} - 120\text{ m}$ | ~80 – 140 | Trực quan hóa sinh động cấu trúc tầng rừng, phân biệt cây cao/thấp, tán rộng/hẹp khi di chuyển trên rừng. |
| **LOD3** | *Detailed Reconstructed Crown Mesh* | Lưới đa diện 3D (`ConvexHull` tái tạo trực tiếp từ đám mây điểm LiDAR của chính tán cây đó) kết hợp cấu trúc thân gốc. | $< 55\text{ m}$ | ~150 – 350+ | Kiểm tra chi tiết hình thái thực tế bất đối xứng của từng cá thể cây, chồng lớp trực tiếp với đám mây điểm gốc. |

---

## 7. Kế Hoạch Kiểm Thử & Nghiệm Thu (Verification Plan)

### 7.1. Kiểm thử tự động Backend & Biên dịch Frontend
```powershell
# 1. Kiểm thử toàn bộ pipeline LiDAR -> DTM/DSM/CHM -> Tách cây -> LOD -> Sinh khối -> API
cd C:\Users\Admin\.gemini\antigravity\scratch\forest-lidar-gis3d\backend
.\.venv\Scripts\pytest tests/test_pipeline.py -v

# 2. Kiểm tra kiểu dữ liệu TypeScript và đóng gói Production cho WebGIS 3D
cd C:\Users\Admin\.gemini\antigravity\scratch\forest-lidar-gis3d\frontend
npx tsc --noEmit
npm run build
```

### 7.2. Kiểm chứng trực quan Đầu-Cuối trên Trình duyệt
1. Khởi chạy Backend trên cổng `8000` và Frontend trên cổng `5173`.
2. Xác nhận chuyển đổi mượt mà giữa 5 bảng màu Point Cloud, bật/tắt lưới địa hình DTM và mặt tán DSM/CHM, kéo thanh cắt dọc 3D (*Cross-Section*).
3. Xác nhận cả hai chế độ `Auto LOD` (zoom xa/gần) và khóa cứng `LOD0 → LOD1 → LOD2 → LOD3` đều cập nhật tức thì hình học cây và bộ đếm **Triangles / FPS** trên HUD.
4. Click chọn cây 3D kiểm tra thẻ thông số sinh khối, kiểm tra đồng bộ góc nhìn trên bản đồ 2D và tải thử tệp `.tif` / `.geojson` / `.csv`.

