import { expect, test, type BrowserContext, type Locator, type Page } from "@playwright/test";
import * as fs from "node:fs";
import * as path from "node:path";

const WORKSPACE_SHOT_DIR = "D:/sources/forest-lidar-gis3d/docs/qa_screenshots";
const ARTIFACT_SHOT_DIR =
  "C:/Users/Admin/.gemini/antigravity/brain/82e23a36-54d6-498c-bc7a-5470c7df369d/qa_screenshots";
const SAMPLE_LAZ_PATH = "D:/sources/forest-lidar-gis3d/backend/data/raw/MixedConifer.laz";
const UPLOADED_CLEANUP_PATH =
  "D:/sources/forest-lidar-gis3d/backend/data/raw/qa_valid_upload.laz";
const UPLOADED_PROCESSED_DIR =
  "D:/sources/forest-lidar-gis3d/backend/data/processed/custom_qa_valid_upload";

fs.mkdirSync(WORKSPACE_SHOT_DIR, { recursive: true });
fs.mkdirSync(ARTIFACT_SHOT_DIR, { recursive: true });

function parseIntMetric(text: string | null): number {
  const digits = (text ?? "").replace(/[^0-9]/g, "");
  return Number(digits || "0");
}

function parseFloatMetric(text: string | null): number {
  const match = (text ?? "").match(/-?\d+(\.\d+)?/);
  return match ? Number(match[0]) : 0;
}

async function captureBoth(page: Page, filename: string): Promise<void> {
  const buf = await page.screenshot({ fullPage: false });
  fs.writeFileSync(path.join(WORKSPACE_SHOT_DIR, filename), buf);
  fs.writeFileSync(path.join(ARTIFACT_SHOT_DIR, filename), buf);
}

async function setRangeValue(locator: Locator, value: number): Promise<void> {
  await locator.evaluate((el, val) => {
    const input = el as HTMLInputElement;
    const setter = Object.getOwnPropertyDescriptor(
      window.HTMLInputElement.prototype,
      "value"
    )?.set;
    setter?.call(input, String(val));
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.dispatchEvent(new Event("change", { bubbles: true }));
  }, value);
}

async function waitForSceneReady(page: Page): Promise<void> {
  await expect(page.getByTestId("loading-overlay")).toBeHidden({ timeout: 90_000 });
  await expect(page.getByTestId("hud-telemetry")).toBeVisible();
  await expect(page.getByTestId("biomass-kpi-panel")).toBeVisible();
  await page.waitForTimeout(450);
}

async function getWebGlPixelStats(page: Page): Promise<{
  nonStudioPixels: number;
  topSkyLuma: number;
  signature: string;
}> {
  return page.evaluate(() => {
    const src = document.querySelector(
      '[data-testid="three-viewport"] canvas'
    ) as HTMLCanvasElement | null;
    if (!src) return { nonStudioPixels: 0, topSkyLuma: 0, signature: "" };
    const off = document.createElement("canvas");
    off.width = 120;
    off.height = 80;
    const ctx = off.getContext("2d");
    if (!ctx) return { nonStudioPixels: 0, topSkyLuma: 0, signature: "" };
    ctx.drawImage(src, 0, 0, off.width, off.height);
    const data = ctx.getImageData(0, 0, off.width, off.height).data;
    let nonStudioPixels = 0;
    let hash = 2166136261;
    let skySum = 0;
    let skySamples = 0;

    for (let y = 0; y < off.height; y++) {
      for (let x = 0; x < off.width; x++) {
        const i = (y * off.width + x) * 4;
        const r = data[i];
        const g = data[i + 1];
        const b = data[i + 2];
        // Studio dark background is ~ (11, 18, 32)
        if (Math.abs(r - 11) + Math.abs(g - 18) + Math.abs(b - 32) > 22) {
          nonStudioPixels++;
        }
        if (y >= 2 && y <= 10 && x >= 35 && x <= 85) {
          skySum += 0.299 * r + 0.587 * g + 0.114 * b;
          skySamples++;
        }
        hash = ((hash ^ r ^ (g << 4) ^ (b << 8)) >>> 0) * 16777619;
      }
    }
    return {
      nonStudioPixels,
      topSkyLuma: skySamples > 0 ? skySum / skySamples : 0,
      signature: (hash >>> 0).toString(16),
    };
  });
}

test.describe.serial("Forest LiDAR GIS 3D — 18-Case Enhancement & QA Suite", () => {
  let context: BrowserContext;
  let page: Page;
  let treeCountMixed = 0;
  let allowExpected400 = false;
  let observedExpected400 = false;
  const consoleErrors: string[] = [];
  const pageErrors: string[] = [];

  test.beforeAll(async ({ browser }) => {
    context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    page = await context.newPage();
    page.on("console", (msg) => {
      if (msg.type() === "error") {
        const text = msg.text();
        if (allowExpected400 && text.includes("status of 400")) {
          observedExpected400 = true;
          return;
        }
        consoleErrors.push(text);
      }
    });
    page.on("pageerror", (err) => {
      pageErrors.push(err.message);
    });
  });

  test.afterAll(async () => {
    await context.close();
    if (fs.existsSync(UPLOADED_CLEANUP_PATH)) {
      fs.unlinkSync(UPLOADED_CLEANUP_PATH);
    }
    if (fs.existsSync(UPLOADED_PROCESSED_DIR)) {
      fs.rmSync(UPLOADED_PROCESSED_DIR, { recursive: true, force: true });
    }
  });

  test("TC01: Initial MixedConifer load & real WebGL pixel verification", async () => {
    test.setTimeout(90_000);
    await page.goto("/", { waitUntil: "domcontentloaded" });
    await waitForSceneReady(page);

    treeCountMixed = parseIntMetric(await page.getByTestId("kpi-tree-count").textContent());
    expect(treeCountMixed).toBeGreaterThan(50);

    const stats = await getWebGlPixelStats(page);
    expect(stats.nonStudioPixels).toBeGreaterThan(1500);
    await captureBoth(page, "tc01_initial_webgl_pixels.png");
  });

  test("TC02: Strict LOD0 < LOD1 < LOD2 < LOD3 triangle progression & visual change", async () => {
    const triByLod: Record<number, number> = {};
    const sigByLod: Record<number, string> = {};
    for (const lvl of [0, 1, 2, 3] as const) {
      await page.getByTestId(`btn-lod-${lvl}`).click();
      await expect(page.getByTestId("hud-lod-counts")).toContainText(
        `L${lvl}: ${treeCountMixed}`
      );
      await page.waitForTimeout(450);
      triByLod[lvl] = parseIntMetric(await page.getByTestId("hud-triangles").textContent());
      sigByLod[lvl] = (await getWebGlPixelStats(page)).signature;
      await captureBoth(page, `tc02_lod${lvl}.png`);
    }
    expect(triByLod[0]).toBeLessThan(triByLod[1]);
    expect(triByLod[1]).toBeLessThan(triByLod[2]);
    expect(triByLod[2]).toBeLessThan(triByLod[3]);
    expect(triByLod[3]).toBeGreaterThan(350_000);
    expect(new Set(Object.values(sigByLod)).size).toBeGreaterThanOrEqual(3);
  });

  test("TC03: Auto-LOD camera distance presets (38m near vs 260m far)", async () => {
    const extractLod = (txt: string | null, lvl: number): number => {
      const m = (txt ?? "").match(new RegExp(`L${lvl}:\\s*(\\d+)`));
      return m ? Number(m[1]) : 0;
    };

    await page.getByTestId("btn-lod-auto").click();
    await page.getByRole("button", { name: "38m" }).click();
    await page.waitForTimeout(450);
    const nearText = await page.getByTestId("hud-lod-counts").textContent();
    expect(nearText).toContain("LOD (Auto)");
    const nearL3 = extractLod(nearText, 3);
    const nearL0 = extractLod(nearText, 0);
    expect(nearL3 + extractLod(nearText, 2)).toBeGreaterThan(100);
    await captureBoth(page, "tc03_auto_lod_near_38m.png");

    await page.getByRole("button", { name: "260m" }).click();
    await page.waitForTimeout(450);
    const farText = await page.getByTestId("hud-lod-counts").textContent();
    const farL0 = extractLod(farText, 0);
    const farL3 = extractLod(farText, 3);
    expect(farL0).toBeGreaterThan(180);
    expect(farL0).toBeGreaterThan(nearL0);
    expect(farL3).toBeLessThanOrEqual(nearL3);
    await captureBoth(page, "tc03_auto_lod_far_260m.png");

    await page.getByRole("button", { name: "Reset View" }).click();
    await page.waitForTimeout(350);
  });

  test("TC04: Surface TIN/DSM modes & all 5 Point Cloud color palettes", async () => {
    await page.getByTestId("btn-dsm-solid").click();
    await page.getByTestId("btn-dtm-wireframe").click();
    for (const mode of ["elevation", "classification", "intensity", "tree_id", "chm"] as const) {
      await page.getByTestId("select-pc-color").selectOption(mode);
      await page.waitForTimeout(220);
      if (mode === "classification") {
        await captureBoth(page, "tc04_surfaces_tin_dsm_asprs.png");
      }
    }
    await page.getByTestId("btn-dtm-solid").click();
    await page.getByTestId("btn-dsm-off").click();
    await expect(page.getByTestId("btn-dsm-off")).toHaveClass(/active/);
    await page.waitForTimeout(200);
  });

  test("TC05: 3D Cross-Section 50% & Raycaster rejects clipped invisible region (AUD-08)", async () => {
    await page.getByTestId("select-pc-color").selectOption("tree_id");
    await setRangeValue(page.getByTestId("slider-cross-section"), 0.5);
    await page.waitForTimeout(450);

    const rect = await page.locator('[data-testid="three-viewport"] canvas').boundingBox();
    expect(rect).toBeTruthy();
    await page.mouse.click(rect!.x + rect!.width * 0.88, rect!.y + rect!.height * 0.52);
    await page.waitForTimeout(250);
    await expect(page.getByTestId("tree-inspector-card")).toBeHidden();
    await captureBoth(page, "tc05_cross_section_50_raycast_guard.png");

    await setRangeValue(page.getByTestId("slider-cross-section"), 1.0);
    await page.getByTestId("select-pc-color").selectOption("chm");
    await page.waitForTimeout(350);
  });

  test("TC06: Direct 3D WebGL canvas raycast click selects tree & closes TreeInspectorCard", async () => {
    const screenPt = await page.evaluate(() => {
      const mgr = (window as unknown as {
        __forestScene?: { getTreeScreenPoint: (id: number) => { x: number; y: number } | null };
      }).__forestScene;
      return mgr?.getTreeScreenPoint(1) ?? null;
    });
    expect(screenPt).toBeTruthy();

    await page.mouse.click(screenPt!.x, screenPt!.y);
    await page.waitForTimeout(350);
    const card = page.getByTestId("tree-inspector-card");
    await expect(card).toBeVisible();
    await expect(card).toContainText("Cá thể Cây #");
    await captureBoth(page, "tc06_canvas_click_tree_inspector.png");

    await page.getByRole("button", { name: "Đóng thẻ cây" }).click();
    await expect(card).toBeHidden();
  });

  test("TC07: Synced 2D GIS Map click navigation & CHM/Biomass toggle", async () => {
    const mapCanvas = page.locator('[data-testid="map-2d-panel"] canvas');
    const box = await mapCanvas.boundingBox();
    expect(box).toBeTruthy();
    await page.mouse.click(box!.x + box!.width * 0.32, box!.y + box!.height * 0.32);
    await page.waitForTimeout(350);
    await page.getByTestId("btn-map2d-biomass").click();
    await page.waitForTimeout(300);
    await captureBoth(page, "tc07_map2d_interaction.png");
    await page.getByTestId("btn-map2d-chm").click();
    await page.getByRole("button", { name: "Reset View" }).click();
  });

  test("TC08: Upload valid .laz file via UI & render uploaded forest scene", async () => {
    test.setTimeout(90_000);
    const fileInput = page.locator('input[type="file"][accept=".las,.laz"]');
    const buf = fs.readFileSync(SAMPLE_LAZ_PATH);
    await fileInput.setInputFiles({
      name: "qa_valid_upload.laz",
      mimeType: "application/octet-stream",
      buffer: buf,
    });
    await waitForSceneReady(page);
    await expect(page.getByTestId("select-dataset")).toHaveValue("custom_qa_valid_upload");
    expect(parseIntMetric(await page.getByTestId("kpi-tree-count").textContent())).toBeGreaterThan(
      50
    );
    await captureBoth(page, "tc08_upload_valid_laz.png");
  });

  test("TC09: Reject corrupt .laz upload with clear error banner & keep app healthy (AUD-02)", async () => {
    allowExpected400 = true;
    observedExpected400 = false;
    const fileInput = page.locator('input[type="file"][accept=".las,.laz"]');
    await fileInput.setInputFiles({
      name: "qa_corrupt_bad.laz",
      mimeType: "application/octet-stream",
      buffer: Buffer.from("CORRUPT_TEXT_NOT_A_VALID_LAS_FILE"),
    });

    await expect(page.getByTestId("loading-overlay")).toBeHidden({ timeout: 20_000 });
    const errBanner = page.getByTestId("error-banner");
    await expect(errBanner).toBeVisible();
    await expect(errBanner).toContainText("Tải lên thất bại (400)");
    expect(observedExpected400).toBe(true);
    await captureBoth(page, "tc09_upload_corrupt_error_banner.png");
    allowExpected400 = false;

    await page.getByTestId("select-dataset").selectOption("mixed_conifer");
    await waitForSceneReady(page);
  });

  test("TC10: Toggle all 3D layers OFF (0 triangles / 0 points) & restore", async () => {
    await page.getByTestId("toggle-pointcloud").uncheck();
    await page.getByTestId("toggle-trees").uncheck();
    await page.getByTestId("btn-dtm-off").click();
    await page.getByTestId("btn-dsm-off").click();
    await page.waitForTimeout(350);

    expect(parseIntMetric(await page.getByTestId("hud-triangles").textContent())).toBe(0);
    expect(await page.getByTestId("hud-telemetry").textContent()).toContain("Points: 0");
    await captureBoth(page, "tc10_all_layers_off_zero_state.png");

    await page.getByTestId("toggle-pointcloud").check();
    await page.getByTestId("toggle-trees").check();
    await page.getByTestId("btn-dtm-solid").click();
    await page.waitForTimeout(350);
    expect(parseIntMetric(await page.getByTestId("hud-triangles").textContent())).toBeGreaterThan(
      50_000
    );
  });

  test("TC11: Rapid dataset switch race-condition protection (AUD-07)", async () => {
    test.setTimeout(90_000);
    const select = page.getByTestId("select-dataset");
    await select.selectOption("megaplot");
    await page.waitForTimeout(60);
    await select.selectOption("mixed_conifer");
    await waitForSceneReady(page);

    await expect(select).toHaveValue("mixed_conifer");
    expect(parseIntMetric(await page.getByTestId("kpi-tree-count").textContent())).toBe(
      treeCountMixed
    );
    await captureBoth(page, "tc11_race_condition_mixed_conifer_wins.png");
  });

  test("TC12: Megaplot + Tropical (Chave 2014) + 2D Biomass Heatmap + Mixed LOD0-LOD3", async () => {
    test.setTimeout(120_000);
    await page.getByTestId("select-dataset").selectOption("megaplot");
    await waitForSceneReady(page);
    await page.getByTestId("btn-biome-tropical").click();
    await page.getByTestId("btn-reprocess").click();
    await waitForSceneReady(page);

    expect(parseIntMetric(await page.getByTestId("kpi-tree-count").textContent())).toBeGreaterThan(
      1000
    );
    await page.getByTestId("btn-map2d-biomass").click();
    await page.locator('[data-testid="top-trees-table"] tbody tr').first().click();
    await expect(page.getByTestId("tree-inspector-card")).toBeVisible();
    await page.waitForTimeout(450);
    await captureBoth(page, "tc12_megaplot_tropical_mixed_lods.png");
  });

  test("TC13: Cache isolation & exact CSV export match across Tropical vs Conifer (AUD-01)", async () => {
    test.setTimeout(90_000);
    const troRow = page.locator('[data-testid="top-trees-table"] tbody tr').first();
    const troTreeId = (await troRow.locator("td").nth(0).textContent())?.replace("#", "").trim();
    const troUiAgb = parseFloatMetric(await troRow.locator("td").nth(3).textContent());
    const troCsvHref = await page
      .getByTestId("export-link-forest_inventory.csv")
      .getAttribute("href");
    expect(troCsvHref).toBeTruthy();

    const troCsvResp = await page.request.get(troCsvHref!);
    expect(troCsvResp.status()).toBe(200);
    const troCsvText = await troCsvResp.text();
    const troMatchLine = troCsvText
      .split(/\r?\n/)
      .find((ln) => ln.startsWith(`${troTreeId},`));
    expect(troMatchLine).toBeTruthy();
    const troCsvAgb = Number(troMatchLine!.split(",")[10]);
    expect(troCsvAgb).toBeCloseTo(troUiAgb, 1);

    await page.getByTestId("btn-biome-conifer").click();
    await page.getByTestId("btn-reprocess").click();
    await waitForSceneReady(page);

    const conRow = page.locator('[data-testid="top-trees-table"] tbody tr').first();
    const conTreeId = (await conRow.locator("td").nth(0).textContent())?.replace("#", "").trim();
    const conUiAgb = parseFloatMetric(await conRow.locator("td").nth(3).textContent());
    const conCsvHref = await page
      .getByTestId("export-link-forest_inventory.csv")
      .getAttribute("href");
    expect(conCsvHref).toBeTruthy();
    expect(conCsvHref).not.toBe(troCsvHref);

    const conCsvResp = await page.request.get(conCsvHref!);
    expect(conCsvResp.status()).toBe(200);
    const conCsvText = await conCsvResp.text();
    const conMatchLine = conCsvText
      .split(/\r?\n/)
      .find((ln) => ln.startsWith(`${conTreeId},`));
    expect(conMatchLine).toBeTruthy();
    const conCsvAgb = Number(conMatchLine!.split(",")[10]);
    expect(conCsvAgb).toBeCloseTo(conUiAgb, 1);
    expect(conCsvAgb).not.toBe(troCsvAgb);
    await captureBoth(page, "tc13_cache_export_isolation_conifer.png");
  });

  test("TC14: All 6 GIS export artifacts valid (.tif, .geojson, .csv) & zero errors so far", async () => {
    const exportLinks = page.locator('[data-testid="gis-exports-panel"] a');
    const linkCount = await exportLinks.count();
    expect(linkCount).toBe(6);

    for (let i = 0; i < linkCount; i++) {
      const href = await exportLinks.nth(i).getAttribute("href");
      expect(href).toBeTruthy();
      const resp = await page.request.get(href!);
      expect(resp.status()).toBe(200);
      const buf = await resp.body();
      expect(buf.length).toBeGreaterThan(100);
      if (href!.endsWith(".tif")) {
        const magic = buf.subarray(0, 2).toString("ascii");
        expect(["II", "MM"]).toContain(magic);
      } else if (href!.endsWith(".geojson")) {
        const parsed = JSON.parse(buf.toString("utf-8"));
        expect(parsed.type).toBe("FeatureCollection");
        expect(parsed.features.length).toBeGreaterThan(0);
      }
    }

    await page.locator(".sidebar-right").evaluate((el) => (el.scrollTop = 0));
    await captureBoth(page, "tc14_final_exports_verified.png");
    expect(pageErrors).toEqual([]);
    expect(consoleErrors).toEqual([]);
  });

  test("TC15: Botanical @dgreenheck/ez-tree close-up LOD3 & Conifer vs Broadleaf morphology", async () => {
    test.setTimeout(90_000);
    await page.getByTestId("select-dataset").selectOption("mixed_conifer");
    await waitForSceneReady(page);

    // Hide Point Cloud to inspect pure botanical 3D trees + geological terrain plinth
    await page.getByTestId("toggle-pointcloud").uncheck();
    await page.getByTestId("btn-lod-3").click();
    await page.getByRole("button", { name: "85m" }).click();
    await page.getByTestId("btn-lod-3").click();
    await page.waitForTimeout(550);

    const coniferStats = await getWebGlPixelStats(page);
    const coniferTris = parseIntMetric(await page.getByTestId("hud-triangles").textContent());
    expect(coniferTris).toBeGreaterThan(400_000);
    expect(coniferStats.nonStudioPixels).toBeGreaterThan(2500);
    await captureBoth(page, "tc15_botanical_eztree_conifer_lod3.png");

    // Switch biome to Tropical/Broadleaf (Oak & Ash archetypes) and verify visual change
    await page.getByTestId("btn-biome-tropical").click();
    await page.getByTestId("btn-reprocess").click();
    await waitForSceneReady(page);
    await page.getByRole("button", { name: "85m" }).click();
    await page.getByTestId("btn-lod-3").click();
    await page.waitForTimeout(550);

    const broadleafStats = await getWebGlPixelStats(page);
    expect(broadleafStats.signature).not.toBe(coniferStats.signature);
    await captureBoth(page, "tc15_botanical_eztree_broadleaf_lod3.png");
  });

  test("TC16: Environment backdrop switch (Atmospheric Sky vs Dark GIS Studio) & Terrain Plinth", async () => {
    await page.getByTestId("btn-lod-auto").click();
    await page.getByRole("button", { name: "Reset View" }).click();
    await page.waitForTimeout(450);
    const skyStats = await getWebGlPixelStats(page);

    await page.getByTestId("btn-env-studio").click();
    await expect(page.getByTestId("btn-env-studio")).toHaveClass(/active/);
    await expect
      .poll(async () => (await getWebGlPixelStats(page)).topSkyLuma, { timeout: 6_000 })
      .toBeLessThan(skyStats.topSkyLuma - 12);

    const studioStats = await getWebGlPixelStats(page);
    expect(studioStats.nonStudioPixels).toBeGreaterThan(1400);
    await captureBoth(page, "tc16_studio_backdrop_geological_plinth.png");

    // Restore Sky backdrop & Point Cloud
    await page.getByTestId("btn-env-sky").click();
    await expect(page.getByTestId("btn-env-sky")).toHaveClass(/active/);
    await page.getByTestId("toggle-pointcloud").check();
    await page.waitForTimeout(350);
  });

  test("TC17: Workstation dock collapse/expand resize & responsive zero-overflow layout", async () => {
    const canvas = page.locator('[data-testid="three-viewport"] canvas');
    const boxInitial = await canvas.boundingBox();
    expect(boxInitial).toBeTruthy();

    await page.getByTestId("btn-toggle-left-panel").click();
    await expect(page.locator(".sidebar-left")).toBeHidden();
    await page.getByTestId("btn-toggle-right-panel").click();
    await expect(page.locator(".sidebar-right")).toBeHidden();

    await expect
      .poll(async () => (await canvas.boundingBox())?.width ?? 0, { timeout: 8_000 })
      .toBeGreaterThan(boxInitial!.width + 500);
    await page.waitForTimeout(350);
    await captureBoth(page, "tc17_fullbleed_workstation_viewport.png");

    // Re-open both docks and verify responsive 1200x800 has zero horizontal page overflow
    await page.getByTestId("btn-toggle-left-panel").click();
    await expect(page.locator(".sidebar-left")).toBeVisible();
    await page.getByTestId("btn-toggle-right-panel").click();
    await expect(page.locator(".sidebar-right")).toBeVisible();
    await page.setViewportSize({ width: 1200, height: 800 });
    await page.waitForTimeout(300);
    const hasOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > window.innerWidth
    );
    expect(hasOverflow).toBe(false);

    await page.setViewportSize({ width: 1440, height: 900 });
    await page.waitForTimeout(300);
  });

  test("TC18: Parameter sensitivity edge case (Grid 1.0m + Min Height 5.0m) & clean logs", async () => {
    test.setTimeout(90_000);
    await page.getByTestId("btn-biome-conifer").click();
    await page.getByTestId("btn-grid-res-1").click();
    await setRangeValue(page.getByTestId("slider-min-tree-height"), 5.0);
    await page.getByTestId("btn-reprocess").click();
    await waitForSceneReady(page);

    const filteredCount = parseIntMetric(await page.getByTestId("kpi-tree-count").textContent());
    expect(filteredCount).toBeGreaterThan(10);
    expect(filteredCount).toBeLessThan(treeCountMixed);
    await captureBoth(page, "tc18_parameter_sensitivity_reprocess.png");

    // Restore default 0.5m / 2.0m conifer baseline
    await page.getByTestId("btn-grid-res-0.5").click();
    await setRangeValue(page.getByTestId("slider-min-tree-height"), 2.0);
    await page.getByTestId("btn-reprocess").click();
    await waitForSceneReady(page);

    expect(pageErrors).toEqual([]);
    expect(consoleErrors).toEqual([]);
  });
});
