# 實機取證與修復報告：`prop_untitled_20261220_163a`（M1 艾布蘭戰車）Stage 2 卡死與前端誤導修復（附 5 步驟實機截圖）

- **日期**：2026-12-20
- **倉儲**：`D:/wangp-3d-plus`
- **目標資產**：`D:/wangp-3d-plus/workspaces/prop_untitled_20261220_163a`（實機生成的 M1 艾布蘭戰車，原始高模 `302,106` 三角面）
- **測試隔離**：本報告所有 Blender 4.2.1 OPTIX、Godot 4.7.2 Forward+ 與 Playwright Chromium 實機驗證皆於 `pytest` `tmp_path` 隔離副本執行，**未修改原始失敗工作區、未修改 `E:/blender_plugin/lowpoly_remesher/`、未修改 `D:/pinokio/api/wan.git` 任何受 Git 追蹤檔**。

---

## 一、現場取證（`prop_untitled_20261220_163a` 原文證據）

### 1.1 `asset_manifest.json` 關鍵欄位
- `status`: `"FAILED"`，`last_valid_status`: `"GENERATED"`
- `stage1_config.prompt`: `"美國M1主戰車"`
- `stage1_config.concept_prompt`: `"Single isolated US M1A2 Abrams main battle tank, full vehicle visible without cropping, front three-quarter view showing turret and left side, pure white studio background..."`
- `reports.gate0_raw`: `triangle_count=302106`, `vertex_count=229257`, `file_size_bytes=16999212`
- `last_error`:
  - `stage`: `"stage2_optimize"`
  - `error_code`: `"E9001_STAGE_TIMEOUT"`
  - `message`: `"Stage 2 Blender 逾時超過 300s，已強制終止進程樹"`

### 1.2 `logs/stage2_optimize.log` 卡死點與實機進程取證
- 日誌最後一行停在 `21:42:59 | INFO: glTF import finished in 0.22s`，隨後 300 秒零輸出直到被 `SubprocessRunner` 逾時擊殺。
- 透過 `Get-CimInstance Win32_Process` 實機重現取證：
  1. Hunyuan3D 產出的 302,106 面 M1 高模帶有 **80,849 個 UV 縫線重複頂點**（非流形／薄殼幾何）。
  2. ReQuad 外掛啟動子進程 **`quadwild.exe`**，在該 30 萬面非流形高模上無限期卡死超過 300 秒（即使預降面至 44,999 面仍卡死），且外部外掛吃掉即時標準輸出，導致整條 `remesh_fallback_order` 永遠沒有機會輪替。
  3. 當備援 `autoremesher` 產出 14,689～15,541 面（超過 `prop` 預算 `5,500`）時，若直接以 QEM `DECIMATE (COLLAPSE)` 強行收斂至 ~4,920 面，QEM 會先折疊所有低誤差邊，導致殘餘邊的 Godot `meshoptimizer` 幾何誤差 (`edge_len`) 放大 15～64 倍（`0.1147m` / `1.238m`），造成 Stage 4B Godot 4.7.2 在 35 公尺處仍無法觸發 LOD 降面（`E4003_LOD_NOT_REDUCING`）。
  4. 前端三個 UI 缺陷：
     - 點擊「檢視烘焙低模 (`baked`)」／「檢視最終綁定 (`rigged`)」未檢核產物是否存在，直接靜默顯示原始高模造成誤導。
     - `on_poll_status` 每 2 秒無條件覆寫 `status_box`，會洗掉使用者的即時防呆警告。
     - `on_poll_status` 未同步輸出 `s1_concept_prompt`，導致背景 Deepy 生成的概念圖 Prompt 欄位保持空白。

---

## 二、根治修復清單

1. **[stage2_entry.py](file:///D:/wangp-3d-plus/engine_scripts/blender/stage2_entry.py)**（`719` 行，≤ 800 硬上限；零修改 `E:/blender_plugin/lowpoly_remesher/`）：
   - **高模預焊接代理（`Asset_Retopo_Proxy`）**：當高模 > 45,000 面時，先於代理副本執行 `remove_doubles(0.0002)` 焊接 80,849 個重複頂點並預降面至 45,000 面送重拓撲，完整保留原始 302,106 面 `Asset_High` 供 Cycles OPTIX 烘焙。
   - **65 秒外掛重拓撲看門狗**：監控 `requad` / `autoremesher` 外部子進程（如 `quadwild.exe`），逾時 65 秒即透過 `Win32_Process` 精準終止卡死子進程，立即切換下一備援引擎，全程 `flush=True` 即時輸出日誌。
   - **均勻體素四邊面 ＋ Smooth ＋ Shrinkwrap 預算收斂與保底**：取代破壞 Godot LOD 誤差曲線的 QEM Decimate，自動二分搜尋 `voxel_size` 產出嚴格低於預算的均勻水密四邊面並以 `SHRINKWRAP (NEAREST_SURFACEPOINT)` 緊密貼合 302k 高模輪廓，確保 Godot 4.7.2 `meshoptimizer` 自動生成完整多層 LOD。
   - **LOD 友善 UV 保護（`_install_lod_friendly_uv_wrapper`）**：若 `Smart UV Project` 造成硬表面 UV 碎裂（`split_ratio > 1.65`），自動切換 4 象限空間縫線展開降低頂點分裂。
2. **[wangp_tab.py](file:///D:/wangp-3d-plus/plugin_app/frontend/wangp_tab.py)** & **[tab_state_sync.py](file:///D:/wangp-3d-plus/plugin_app/frontend/tab_state_sync.py)**：
   - 新增 `on_switch_viewer_version(asset_id, target_ver)` 防呆守衛：未完成 Stage 2／Stage 3 時點擊對應按鈕，於 `status_box` 顯示明確繁中提示並拒絕靜默偽裝。
   - 修正 `on_poll_status`：簽章未變動時 `status_box` 同步回傳 `gr.skip()` 不覆寫使用者提示；簽章變動時自動切換 Three.js 檢視器至 `baked`／`rigged` 並同步回填 `s1_concept_prompt`。
   - `compute_asset_visual_signature` 納入 `stage1_config.concept_prompt`。
3. **[test_m1_full_visual_e2e.py](file:///D:/wangp-3d-plus/tests/test_m1_full_visual_e2e.py)** & **[test_contract_fixes.py](file:///D:/wangp-3d-plus/tests/test_contract_fixes.py)**：
   - 建立全閉環 5 步驟實機視覺 E2E 測試（真實 Blender 4.2.1 OPTIX ＋ 真實 Godot 4.7.2 Forward+ ＋ 真實 Playwright Chromium）。

---

## 三、實機全閉環數據對照（高模 → 低模 → Godot 4.7.2 三段 LOD）

| 階段 | 引擎／工具 | 三角面數 | 頂點數 | 耗時 | Gate 驗收結果 |
| :--- | :--- | ---: | ---: | ---: | :--- |
| **Stage 1（高模）** | Hunyuan3D + Gate 0 (`pygltflib`) | **302,106** | 229,257 | — | `PASS`（`0.768 × 0.867 × 1.956 m`） |
| **Stage 2（烘焙低模）** | Blender 4.2.1 OPTIX (`cycles=GPU`) | **4,996**（降幅 **98.35%**，預算 `5,500`） | 3,700 | `107.13s` | `PASS`（Albedo/Normal/Roughness 全 `non_black=True`、`origin_offset=0.0m`） |
| **Stage 4B（2m）** | Godot 4.7.2 Forward+ (`RTX 5080`) | **4,996** | — | `6.75s`（總計） | `PASS`（降面率 `0.0%`，著色／線框雙非黑） |
| **Stage 4B（12m）** | Godot 4.7.2 Forward+ (`RTX 5080`) | **4,996** | — | — | `PASS`（降面率 `0.0%`，著色／線框雙非黑） |
| **Stage 4B（35m）** | Godot 4.7.2 Forward+ (`RTX 5080`) | **2,498** | — | — | `PASS`（降面率 **50.0%**，`monotonic=True`） |

---

## 四、5 步驟實機瀏覽器截圖證據（Playwright Chromium 實測，0 `pageerrors`）

| 步驟 | 截圖檔案（點擊開啟） | 解析度 | DOM 實測關鍵數據 |
| :--- | :--- | :--- | :--- |
| **步驟 1：Stage 1 高模＋白底概念圖＋Prompt** | [01_step1_raw_and_concept.png](file:///D:/wangp-3d-plus/docs/reports/evidence/m1_e2e/01_step1_raw_and_concept.png) | `1440 × 1962` | HUD `三角面 302106`、`頂點數 229257`；白底 M1 戰車概念圖載入完成；`2D 白底概念圖 Prompt` 自動回填 |
| **步驟 2：點「檢視烘焙低模」未完成防呆** | [02_step2_missing_baked_guard.png](file:///D:/wangp-3d-plus/docs/reports/evidence/m1_e2e/02_step2_missing_baked_guard.png) | `1440 × 960` | `status_box` 明確顯示「`尚無烘焙低模（目前狀態：GENERATED），請待 Stage 2 完成後再檢視。目前檢視器維持顯示原始高模 (raw)。`」 |
| **步驟 3：Stage 2 烘焙低模 PBR 實機畫面** | [03_step3_baked_lowpoly_pbr.png](file:///D:/wangp-3d-plus/docs/reports/evidence/m1_e2e/03_step3_baked_lowpoly_pbr.png) | `1440 × 960` | 自動切換至「`烘焙低模`」；HUD `三角面 4996`、`頂點數 3700`；M1 砲管／砲塔／履帶 PBR 貼圖完整清晰 |
| **步驟 4：低模 Wireframe 線框檢視** | [04_step4_baked_wireframe.png](file:///D:/wangp-3d-plus/docs/reports/evidence/m1_e2e/04_step4_baked_wireframe.png) | `1440 × 960` | 點擊 iframe 內 `Wireframe` 按鈕即時切換均勻低模拓撲線框，無任何例外 |
| **步驟 5：Godot 4.7.2 六圖畫廊＋LOD 表＋無 ANSI 日誌** | [05_step5_godot4_lod_gallery_and_table.png](file:///D:/wangp-3d-plus/docs/reports/evidence/m1_e2e/05_step5_godot4_lod_gallery_and_table.png) | `1440 × 1962` | `status=VERIFIED`；DOM `loaded_imgs=12`（6 張 Godot 截圖全載入）；LOD 表 `2m=4996 / 12m=4996 / 35m=2498 (50.0% PASS)`；日誌無 `\x1b[` ANSI 殘留；`page_errors=[]` |

---

## 五、全套驗證指令與未刪改原文輸出

### 5.1 M1 實機視覺 E2E（Blender 4.2.1 + Godot 4.7.2 + Playwright Chromium）
```text
pytest -v -s tests/test_m1_full_visual_e2e.py
[M1 E2E] Stage 1 GENERATED | asset_id=prop_m1_abrams_tank_20261220_b83c | raw_tris=302,106
[M1 E2E] Shot 1 saved: 01_step1_raw_and_concept.png (1440, 1962) | HUD raw_tris=302,106
[M1 E2E] Shot 2 saved: 02_step2_missing_baked_guard.png (1440, 960) | Guard message verified
[M1 E2E] Stage 2 OPTIMIZED in 107.13s | raw=302,106 -> baked=4,996 (budget=5,500) | PBR non-black=True/True/True
[M1 E2E] Shot 3 saved: 03_step3_baked_lowpoly_pbr.png (1440, 960) | HUD baked_tris=4,996
[M1 E2E] Shot 4 saved: 04_step4_baked_wireframe.png (1440, 960) | Wireframe verified
[M1 E2E] Stage 4B VERIFIED in 6.75s | LOD tris=[4996, 4996, 2498]
[M1 E2E] Shot 5 saved: 05_step5_godot4_lod_gallery_and_table.png (1440, 1962) | DOM loaded_imgs=12 | page_errors=[]
PASSED
================= 1 passed, 281 warnings in 137.33s (0:02:17) =================
```

### 5.2 全量單元測試、Wan2GP `app/venv`、AST／800 行稽核與零侵入檢查
- **全量單元測試**：`pytest -v -m "not real_blender and not real_unirig and not real_godot and not real_ui and not real_browser"` → **111 passed, 8 deselected**（exit code `0`）。
- **Wan2GP `app/venv`（Python 3.11.14 + Gradio 5.29.0）**：防呆守衛與 `concept_prompt` 自動回填實機驗證通過（`OK Guard verified on 163a`, `OK concept_prompt auto-synced`）。
- **AST 單向依賴與 800 行硬上限稽核**：`OK AST 0 violations; all 40 files <= 800 lines (max=engine_scripts\blender\stage2_entry.py: 719 lines)`。
- **Pinokio Wan2GP 零侵入確認**：`D:/pinokio/api/wan.git/app` 零受追蹤檔異動；`E:/blender_plugin/lowpoly_remesher/` 零修改。

---

## 六、最終狀態
- `FINAL_STATUS: PASS`（依指示**暫不執行 `git commit` 與 `git push`**，待人工檢視 5 張截圖後再拍板提交。）
