# Walkthrough — Phase 3: Nâng Cấp Mô Hình 3D Thực Vật & Làm Sạch Mã Nguồn

> Xem thêm: [Hồ sơ kỹ thuật & Báo cáo QA (đầy đủ)](./TECHNICAL_SPEC_AND_QA_REPORT.md) · [Kế hoạch kiến trúc Phase 1](./IMPLEMENTATION_PLAN.md) · [Báo cáo Audit Phase 2](./QA_HARDENING_PLAN.md) · [Ảnh đề bài #15](./topic_15_requirement.png)

## Kết quả nghiệm thu

| Cổng kiểm định | Kết quả |
| :--- | :--- |
| `pytest tests/test_pipeline.py -v` | **12 / 12 passed** (`25.20s`, không còn cảnh báo `rasterio`) |
| `tsc && vite build` | **0 lỗi TypeScript**, đóng gói Vite tách chunk sạch cảnh báo |
| Playwright E2E (`@playwright/test` 1.65.2, Google Chrome WebGL thật) | **18 / 18 passed** (`4.8m`) — `TC01–TC14` hồi quy + `TC15–TC18` mới, **0 lỗi Console / PageError** |

> [!NOTE]
> Bộ E2E chạy trực tiếp bằng `@playwright/test` với trình duyệt Chrome WebGL; toàn bộ 23 ảnh chụp minh chứng được lưu tại [`docs/qa_screenshots/`](./qa_screenshots/).

---

## Các nâng cấp chính ở Phase 3

- **Cây thực vật 3D (`LOD2` / `LOD3`):** [ProceduralTreePool.ts](../frontend/src/three/ProceduralTreePool.ts) sử dụng `@dgreenheck/ez-tree` (MIT), sinh 3 biến thể × 2 cấp chi tiết cho mỗi biome (Pine cho lá kim; Oak/Ash cho lá rộng), dùng chung geometry/material và co giãn chuẩn `Z-up` theo chiều cao `H` và đường kính tán `CD` đo từ LiDAR.
- **Đa mức chi tiết (`LOD0–LOD3`):** [TreeLodLayer.ts](../frontend/src/three/TreeLodLayer.ts) — `LOD0` ranh tán 2.5D · `LOD1` lăng trụ tô dải chiều cao · `LOD2` cây thực vật trung bình · `LOD3` cây thực vật chi tiết kết hợp vỏ tán `ConvexHull` LiDAR (làm proxy raycast chính xác theo điểm đo thật).
- **Địa hình & Đế địa chất 3D:** [SurfaceMeshLayer.ts](../frontend/src/three/SurfaceMeshLayer.ts) — DTM tô màu hypsometric kết hợp độ dốc, đường đồng mức kép `2m` / `10m`, và khối đế địa chất 3D (bị cắt đúng theo mặt phẳng `Cross-Section`).
- **Môi trường & Ánh sáng:** [ForestSceneManager.ts](../frontend/src/three/ForestSceneManager.ts) — bổ sung shader vòm trời khí quyển (`SkyDome`), `ACESFilmicToneMapping`, và nút chuyển tức thì giữa **Vòm trời** ↔ **Studio tối**.
- **Làm sạch UI & mã nguồn:** Thu gọn 0 inline `style={{…}}`, bảng màu gộp một nguồn duy nhất tại [colorRamps.ts](../frontend/src/utils/colorRamps.ts), cho phép thu/mở 2 dock bên trên thanh topbar, dùng `affine.Affine` thay `rasterio.transform.from_origin` tại [gis_exporter.py](../backend/app/pipeline/gis_exporter.py), tự dọn cache test tạm `custom_*`, tách bundle Vite (`three` / `recharts` / `eztree`).

---

## Ảnh minh chứng trực quan (Phase 3)

| Kịch bản | Minh chứng |
| :--- | :--- |
| **`TC15` — Cây lá kim `ez-tree` LOD3** | ![TC15 Lá kim LOD3](./qa_screenshots/tc15_botanical_eztree_conifer_lod3.png) |
| **`TC15` — Cây lá rộng `ez-tree` LOD3** | ![TC15 Lá rộng LOD3](./qa_screenshots/tc15_botanical_eztree_broadleaf_lod3.png) |
| **`TC17` — Viewport toàn màn hình (thu 2 dock)** | ![TC17 Viewport toàn màn hình](./qa_screenshots/tc17_fullbleed_workstation_viewport.png) |
| **`TC05` — Mặt cắt dọc 50% cắt cây & đế địa chất** | ![TC05 Mặt cắt dọc 50%](./qa_screenshots/tc05_cross_section_50_raycast_guard.png) |
| **`TC16` — Chế độ Studio tối & đế địa chất** | ![TC16 Studio tối](./qa_screenshots/tc16_studio_backdrop_geological_plinth.png) |
| **`TC12` — Megaplot 1.110 cây nhiệt đới (cận cảnh)** | ![TC12 Megaplot nhiệt đới](./qa_screenshots/tc12_megaplot_tropical_mixed_lods.png) |

---

## Giới hạn đã biết

- FPS `0–3` hiển thị trong ảnh chụp là do Chrome headless chạy WebGL phần mềm (SwiftShader); trên máy có GPU rời/tích hợp ShadowMap được bật và FPS cao hơn nhiều.
- Khóa cứng toàn bộ `Megaplot` (1.110 cây) ở `LOD3` sẽ nặng trên GPU yếu; chế độ mặc định **Auto LOD** giữ ổn định khung hình (hướng tối ưu tiếp theo là gộp bằng `THREE.InstancedMesh`).
- Gói chunk `eztree` (~4 MB, gzip ~3 MB) lớn hơn phần còn lại do thư viện nhúng texture vỏ cây và lá dạng base64.
