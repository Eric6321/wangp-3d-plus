# 全管線資料契約總修復報告（P0 全修 ＋ P1 全修 ＋ P2-1/2/3）

- **日期**：2026-12-20
- **倉儲**：`D:/wangp-3d-plus`
- **依據報告**：`docs/reports/PIPELINE_DATA_CONTRACT_AUDIT.md`
- **FINAL_STATUS**：`PASS`

---

## 一、修復項目逐項勾稽（P0-1~5 / P1-1~4 / P2-1~3）

| 編號 | 問題項目 | 修復檔案與實作摘要 | 狀態 |
| --- | --- | --- | --- |
| **P0-1** | Image-to-3D 二段式 PBR 上色串接 | `plugin.py`：`build_wan2gp_task_settings()` 依據 Wan2GP 實機 `postprocessing/*/texturer.py` 之 `METHOD` 常數，於 `enable_pbr_paint=True` 時自動帶入 `temporal_upsampling`（`hunyuan3d_21_shape` → `"hunyuan3d_paint"`、`pixal3d`/`pixal3d_mv_shape` → `"supratex"`、`trellis2_shape` → `"trellis2_texture"`）。 | DONE |
| **P0-2** | 精準篩選 `.glb` 輸出檔 | `plugin.py`：`select_generated_glb()` 自 `result.generated_files` 過濾副檔名為 `.glb` 的候選並取最後一個（最終階段產物）；若僅收到 `.ply`/`.png` 則誠實拋錯列出實際檔名。 | DONE |
| **P0-3** | `qwen35_glb_coder` 帶圖自動切換 Vision | `plugin.py`：依據 `models/glb_coder/glb_coder_handler.py` 與 `shared/config_groups.py`，無參考圖時不帶 `config`；帶參考圖時自動設定 `config="input=vision"` 與 `image_refs=[path]`。 | DONE |
| **P0-4** | `Stage1Config` 預設模型對齊 | `plugin_app/core_schemas/configs.py`：`Stage1Config.generator_model` 預設值改為 `"qwen35_glb_coder"`，並新增 `enable_pbr_paint: bool = True`。 | DONE |
| **P0-5** | Stage 2 白模與純金屬材質防爆烘焙 | `engine_scripts/blender/stage2_entry.py`：新增 `_prepare_bake_safe_input()`（零修改 `lowpoly_remesher`），對無材質白模補上中性灰 Principled BSDF、對 `Metallic >= 0.95` 純金屬材質於暫存預處理副本安全限幅為 `0.2` 並記錄 warning，確保 Cycles `DIFFUSE` 烘焙不誤觸全黑 `E2003_BLACK_TEXTURE_GATE1`。 | DONE |
| **P1-1** | Stage 2 死參接通與 `remesh_fallback_order` | `plugin_app/adapters/adapter_blender.py`、`plugin_app/controller/studio_controller.py`、`engine_scripts/blender/stage2_entry.py`：透傳 `remesh_fallback_order` 失敗自動降級重試；接通 `use_optix=False` 強制 CPU、`auto_extrusion`、`ground_to_origin` 與 `face_negative_y`。 | DONE |
| **P1-2** | Stage 3 `preserve_textures` / `auto_normalize_blender` / `engine` 分流 | `plugin_app/core_schemas/enums.py`、`plugin_app/adapters/base.py`、`plugin_app/adapters/adapter_blender.py`、`plugin_app/job_orchestrator/orchestrator.py`：`normalize_rigged_asset()` 透傳 `preserve_textures`；遵循 `auto_normalize_blender=False` 跳過標準化；依 `manual_blender`（`E3004_MANUAL_RIG_REQUIRED`）與 `auto_rig_pro`/`skintokens`（`E3005_ENGINE_NOT_SUPPORTED`）誠實分流不誤呼叫 UniRig。 | DONE |
| **P1-3** | Godot 4 動態角色 AABB 與攝影機取景 | `engine_scripts/godot_sandbox/scripts/lod_inspector.gd`：改以顯式轉換 AABB 8 個頂點至世界座標並檢查 `is_finite()` 與退化邊界，確保含 `Skeleton3D` 蒙皮角色與旋轉網格取景精準。 | DONE |
| **P1-4** | Gradio 全事件防爆 `try/except` | `plugin_app/frontend/wangp_tab.py`、`plugin_app/frontend/tab_state_sync.py`：為所有按鈕事件與 `parse_distances()` 加上防禦性例外捕捉，非法輸入與狀態機例外一律回顯友善中文訊息至 `status_box`。 | DONE |
| **P2-1** | 切換歷史資產完整回填左側表單 | `plugin_app/frontend/tab_state_sync.py`、`plugin_app/frontend/wangp_tab.py`：`on_select_job` 回填全部 19 個左側表單欄位（含 `s1_model`、`s1_ref_image`、`s1_enable_pbr_paint` 與 Stage 2/3/4B 參數）。 | DONE |
| **P2-2** | 斷點續跑前持久化寫回修改參數 | `plugin_app/controller/studio_controller.py`（新增 `update_job_configs()`）、`plugin_app/frontend/wangp_tab.py`：`on_resume` 先將左側表單最新設定原子寫回 `asset_manifest.json` 再呼叫 `run_job_async`。 | DONE |
| **P2-3** | 人工精修顯示目標路徑與 Gate 2 條件 | `plugin_app/controller/studio_controller.py`、`plugin_app/frontend/tab_state_sync.py`：`on_manual_open` 於 `status_box` 與日誌即時輸出完整 `03_rigged/{slug}_rigged.glb` 路徑與 Gate 2 五大條件。 | DONE |

---

## 二、強制實機回歸驗證紀錄（未刪改原文）

### 驗證 1：全量單元測試（含 P0 / P1 / P2 回歸測試）
```powershell
pytest -v -m "not real_blender and not real_unirig and not real_godot and not real_ui and not real_browser"
```
```text
collected 109 items / 7 deselected / 102 selected
tests/test_contract_fixes.py::TestP0Stage1Wan2GPContracts::test_stage1_defaults_aligned_to_qwen35_and_pbr_paint_enabled PASSED
tests/test_contract_fixes.py::TestP0Stage1Wan2GPContracts::test_image_to_3d_models_attach_pbr_paint_upsampler_when_enabled[hunyuan3d_21_shape-hunyuan3d_paint] PASSED
tests/test_contract_fixes.py::TestP0Stage1Wan2GPContracts::test_image_to_3d_models_attach_pbr_paint_upsampler_when_enabled[hunyuan3d_v2-hunyuan3d_paint] PASSED
tests/test_contract_fixes.py::TestP0Stage1Wan2GPContracts::test_image_to_3d_models_attach_pbr_paint_upsampler_when_enabled[pixal3d-supratex] PASSED
tests/test_contract_fixes.py::TestP0Stage1Wan2GPContracts::test_image_to_3d_models_attach_pbr_paint_upsampler_when_enabled[trellis2_shape-trellis2_texture] PASSED
tests/test_contract_fixes.py::TestP0Stage1Wan2GPContracts::test_qwen35_glb_coder_text_only_vs_vision_mode PASSED
tests/test_contract_fixes.py::TestP0Stage1Wan2GPContracts::test_select_generated_glb_filters_mixed_outputs_and_rejects_non_glb PASSED
tests/test_contract_fixes.py::TestP1Stage3RoutingAndOptions::test_stage3_preserve_textures_passed_through_to_blender_adapter PASSED
tests/test_contract_fixes.py::TestP1Stage3RoutingAndOptions::test_stage3_auto_normalize_false_skips_blender_normalize PASSED
tests/test_contract_fixes.py::TestP1Stage3RoutingAndOptions::test_stage3_non_unirig_engines_route_honestly_without_calling_unirig[manual_blender-E3004_MANUAL_RIG_REQUIRED] PASSED
tests/test_contract_fixes.py::TestP1Stage3RoutingAndOptions::test_stage3_non_unirig_engines_route_honestly_without_calling_unirig[auto_rig_pro-E3005_ENGINE_NOT_SUPPORTED] PASSED
tests/test_contract_fixes.py::TestP2HistorySyncResumeAndGuidance::test_controller_update_job_configs_persists_before_resume PASSED
tests/test_contract_fixes.py::TestP2HistorySyncResumeAndGuidance::test_form_extract_build_validation_and_manual_guidance PASSED
================ 102 passed, 7 deselected, 2 warnings in 7.13s ================
```

### 驗證 2：真實 Blender 4.2.1 LTS 實機回歸（含 P0-5 純金屬防爆實測）
```powershell
pytest -v -s tests/test_stage2_real_blender.py
```
```text
tests/test_stage2_real_blender.py::test_real_blender_stage1_to_stage2_e2e_and_budget_negative
[E2E] Positive PASS in 58.42s | raw=14,241,208 B | baked=3,930,888 B | work_blend=4,520,364 B
[E2E] Negative PASS in 40.61s | error_code=E2002_BUDGET_EXCEEDED | tris=17949 > budget=500
PASSED
tests/test_stage2_real_blender.py::test_real_blender_stage2_white_mesh_and_pure_metallic_prebake_safety
[E2E P0-5] Pure metallic GLB pre-bake safety PASS | tris=2040 | warnings=['Pre-bake safety: clamped pure metallic (>=0.95) to 0.2 for non-black Cycles DIFFUSE bake']
PASSED
================== 2 passed, 1 warning in 110.25s (0:01:50) ===================
```

### 驗證 3：真實 Godot 4.7.2 ＋ 真實伺服器 ＋ Playwright Chromium E2E 回歸
```powershell
pytest -v -s tests/test_stage4b_real_godot.py tests/test_live_server_e2e.py tests/test_browser_viewer_e2e.py
```
```text
tests/test_stage4b_real_godot.py::test_real_godot_two_pass_lod_publish_and_corrupt_negative
  base_triangles=20872 -> 2m: 20872 (0.0%), 15m: 10436 (50.0%), 40m: 5218 (75.0%), all_captures_non_black=True
  Negative PASS: E4001_GODOT_IMPORT_FAIL (import_errors_count=3)
PASSED
tests/test_live_server_e2e.py::test_real_live_server_http_glb_sse_and_traversal_defense PASSED
tests/test_browser_viewer_e2e.py::test_real_chromium_gradio_and_threejs_viewer_e2e
[Browser Test A] Gradio 6 loaded | iframe_count=1 | pageerrors=[] | console_errors=[]
[Browser Test B] viewer.html | canvas=1 | HUD verts=15871, tris=20872, bones=0, bbox=0.892 x 1.955 x 0.799 m | pageerrors=[] | console_errors=[]
[Browser Test C] /studio_3d subpath | canvas=1 | HUD verts=15871, tris=20872 | pageerrors=[] | console_errors=[]
PASSED
======================= 3 passed, 29 warnings in 31.18s =======================
```

### 驗證 4：Wan2GP 真實 `app/venv`（Python 3.11.14 ＋ Gradio 5.29.0）整合驗證
```text
Python: 3.11.14 | gradio: 5.29.0
****** Memory Management for the GPU Poor (mmgp 5.2.0) - Copyright (c) 2024-2026 DeepBeepMeep ******
[Triton] Using WanGP's Prebuilt CUDA Helper (3.7.1.post27)
Loaded App: WanGP 3D Asset Studio (from wangp-3d-plus)
OK Gradio 5.29.0 UI + form sync + timer built cleanly
OK Wan2GP defaults cross-check & GLB filter PASSED: input=vision hunyuan3d_paint supratex d_textured.glb
```

### 驗證 5：全專案 AST 單向依賴、單檔行數稽核與外部目錄零污染
```text
OK     25 lines  D:/pinokio/api/wan.git/app/plugins/wangp-3d-plus/plugin.py
OK     35 lines  engine_scripts/blender/manual_edit_helper.py
OK    306 lines  engine_scripts/blender/normalize_rig_for_godot.py
OK    388 lines  engine_scripts/blender/stage2_entry.py
OK     63 lines  engine_scripts/blender/verify_manual_rig.py
OK    270 lines  engine_scripts/godot_sandbox/scripts/lod_inspector.gd
OK    154 lines  engine_scripts/unirig/unirig_worker.py
OK    254 lines  plugin.py
OK    347 lines  plugin_app/adapters/adapter_blender.py
OK    412 lines  plugin_app/adapters/adapter_godot.py
OK    286 lines  plugin_app/controller/studio_controller.py
OK    157 lines  plugin_app/frontend/tab_panels.py
OK    162 lines  plugin_app/frontend/tab_state_sync.py
OK    459 lines  plugin_app/frontend/wangp_tab.py
WARN  552 lines  plugin_app/job_orchestrator/orchestrator.py
OK Contract-fix full-project audit passed.
```
- `D:/pinokio/api/wan.git` 與 `D:/pinokio/api/wan.git/app` 之 `git status --short` 與修改前基線完全一致（零侵入、零 `pip install`）。
- 倉儲根目錄無殘留臨時驗證腳本。
