# Phase 7C-2 整合與驗證報告：Deepy 無狀態智慧規劃與兩段式「白底概念圖 → 圖生 3D＋PBR 上色」鏈路

- **日期**：2026-12-20
- **倉儲**：`D:/wangp-3d-plus`
- **依據探測**：`docs/reports/PHASE_7C1_DEEPY_PROBE.md`
- **FINAL_STATUS**：`PASS`

---

## 一、本機已快取 8-step T2I 模型規格核對（唯讀實證）

查核 `D:/pinokio/api/wan.git/app/defaults/` 與 `ckpts/` 確認：

| 模型 ID | 顯示名稱 | 本機已快取權重 | 預設解析度 | 建議步數 | `guidance_scale` | 選定角色 |
| --- | --- | --- | --- | ---: | ---: | --- |
| **`z_image`** | Z-Image Turbo 6B | `ZImageTurbo_quanto_bf16_int8.safetensors` (6,567 MB) ＋ `ZImageTurbo_VAE_bf16.safetensors` (159 MB) | `1024x1024` | `8` | `0` | **預設 8-step 白底概念圖 T2I（`DEFAULT_CONCEPT_T2I_MODEL = "z_image"`）**，6B int8 最省 16GB VRAM 且原生態方形 1024×1024 |
| `krea2_turbo` | Krea 2 Turbo | `Krea2Turbo_quanto_bf16_int8.safetensors` (12,863 MB) | `1024x1024` | `8` | `0` | 選用備援（可於 `Stage1Config.concept_t2i_model` 覆寫） |
| `qwen_image_21_7B` | Qwen Image 2.1 7B | `qwen_image_21_7B_int8_convrot.safetensors` (6,920 MB) | `1024x1024` | `8` | — | 選用備援 |

---

## 二、本次新增與修改檔案清單

| 檔案路徑 | 行數 | 變更類型 | 職責摘要 |
| --- | ---: | --- | --- |
| `plugin_app/core_schemas/configs.py` | 168 | Modified | 新增 `DeepyAssetPlan`；`Stage1Config` 預設對齊 `hunyuan3d_21_shape` 並新增 `use_deepy_planner`、`auto_concept_t2i`、`concept_t2i_model`、`concept_prompt` |
| `plugin_app/core_schemas/manifest.py` | 108 | Modified | `ArtifactPaths` 新增 `concept_image_png` |
| `plugin_app/core_schemas/__init__.py` | 79 | Modified | 匯出 `DeepyAssetPlan` |
| `plugin_app/adapters/deepy_planner.py` | 175 | Added | 無狀態 `DeepyPromptPlanner`（`<think>` 與 Markdown JSON 圍欄剝除、平衡括號擷取、確定性規則優雅降級） |
| `plugin_app/adapters/wan2gp_stage1.py` | 208 | Added | 兩段式 Stage 1 鏈路（Step 1A Deepy 規劃 → Step 1B `z_image` 8-step 白底概念圖 → Step 1C I23D + PBR Paint / T23D，`cancel_event` 分段中斷） |
| `plugin_app/adapters/__init__.py` | 46 | Modified | 匯出 `DeepyPromptPlanner` 與 `wan2gp_stage1` 公開函式 |
| `plugin_app/job_orchestrator/orchestrator.py` | 556 | Modified | Stage 1 完成後自動將 `01_raw/{slug}_concept.png` 寫入 `manifest.artifacts.concept_image_png` |
| `plugin.py` | 210 | Modified | 薄殼維持 210 行；動態綁定 `shared.prompt_enhancer.in_process` 注入 `DeepyPromptPlanner` 與 `run_wan2gp_stage1_pipeline` |
| `plugin_app/controller/studio_controller.py` | 296 | Modified | 新增 `plan_prompt_with_deepy(prompt, seed)` 與 `planner` 注入 |
| `plugin_app/controller/api_router.py` | 239 | Modified | 新增 `POST /studio/plan-prompt` 端點 |
| `plugin_app/frontend/tab_panels.py` | 174 | Modified | Stage 1 新增「Deepy 智慧解析」按鈕、`use_deepy_planner` / `auto_concept_t2i` / `concept_prompt` 與概念圖預覽區 |
| `plugin_app/frontend/tab_state_sync.py` | 174 | Modified | 放寬圖生 3D 於 `auto_concept_t2i=True` 時免手動上傳參考圖；歷史回填與續跑寫回擴充至 22 欄位 |
| `plugin_app/frontend/wangp_tab.py` | 539 | Modified | 綁定 `btn_deepy_plan` 一鍵回填分類／預設／骨架／Prompt／概念圖描述，並於選擇歷史資產時預覽 `concept_image_png` |
| `tests/test_deepy_planner.py` | 191 | Added | 完整覆蓋 `<think>`/JSON 擷取、降級、T2I→I23D+Paint 鏈路、手動圖跳過 T2I、中途取消與 `/studio/plan-prompt` |
| `tests/test_contract_fixes.py` | 206 | Modified | 對齊新預設與 22 欄表單同步驗證 |

---

## 三、強制實機回歸驗證紀錄（未刪改原文）

### 驗證 1：全量單元測試
```powershell
pytest -v -m "not real_blender and not real_unirig and not real_godot and not real_ui and not real_browser"
```
```text
collected 114 items / 7 deselected / 107 selected
================ 107 passed, 7 deselected, 2 warnings in 8.32s ================
```

### 驗證 2：Wan2GP 真實 `app/venv`（Python 3.11.14 ＋ Gradio 5.29.0）
```text
Python: 3.11.14 | gradio: 5.29.0
****** Memory Management for the GPU Poor (mmgp 5.2.0) - Copyright (c) 2024-2026 DeepBeepMeep ******
[Triton] Using WanGP's Prebuilt CUDA Helper (3.7.1.post27)
Loaded App: WanGP 3D Asset Studio (from wangp-3d-plus)
OK Gradio 5.29.0 UI + Deepy widgets built cleanly
OK Default 8-step T2I verified: model=z_image, default=defaults\z_image.json, ckpt=6567 MB
in_process.available() outside running wgp.py: False
Plan result: {"asset_name": "civic ek9 低模遊戲車", "category": "prop", "rig_enabled": false, "optimized_3d_prompt": "civic ek9 低模遊戲車, clean game-ready 3D asset, realistic PBR materials", "concept_image_prompt": "civic ek9 低模遊戲車, isolated single subject, pure white studio background, full object visible without cropping, front three-quarter view, even diffuse studio lighting, sharp material details, no floor shadows, no text, no watermark", "recommended_generator_model": "hunyuan3d_21_shape", "rationale": "已降級使用規則規劃器（Deepy 本地 LLM 離線或獨立模式）：分類=prop，骨架=停用，模型=hunyuan3d_21_shape。"}
```
> **誠實說明**：在獨立 `python.exe` 子程序中未啟動完整 `wgp.py` 主迴圈，故 `shared.prompt_enhancer.in_process.available()` 如預期回報 `False` 並驗證了確定性規則規劃器優雅降級；於 Pinokio 啟動完整 Wan2GP 主程式後，`wgp.py` 會註冊 `_runner` 使其回傳 `True` 並自動呼叫本機 `qwen4_35b_a3b` 且推論完自動卸載 VRAM。

### 驗證 3：真實 Blender Stage 3b ＋ 真實本地伺服器 ＋ Playwright Chromium E2E
```powershell
pytest -v -s tests/test_stage3_real_blender_rig.py tests/test_live_server_e2e.py tests/test_browser_viewer_e2e.py
```
```text
tests/test_stage3_real_blender_rig.py::test_real_blender_stage3b_normalize_manual_verify_and_empty_skeleton PASSED
tests/test_live_server_e2e.py::test_real_live_server_http_glb_sse_and_traversal_defense PASSED
tests/test_browser_viewer_e2e.py::test_real_chromium_gradio_and_threejs_viewer_e2e
[Browser Test A] Gradio 6 loaded | iframe_count=1 | pageerrors=[] | console_errors=[]
[Browser Test B] viewer.html | canvas=1 | HUD verts=15871, tris=20872, bones=0, bbox=0.892 x 1.955 x 0.799 m | pageerrors=[] | console_errors=[]
[Browser Test C] /studio_3d subpath | canvas=1 | HUD verts=15871, tris=20872 | pageerrors=[] | console_errors=[]
PASSED
======================= 3 passed, 29 warnings in 25.33s =======================
```

### 驗證 4：全專案 AST 單向依賴與單檔行數稽核
- 全專案 40 個 `.py` / `.js` / `.gd` 檔案：**0 違規匯入**、全數 `<= 650` 行硬上限（`plugin.py` 僅 210 行；`orchestrator.py` 556 行、`wangp_tab.py` 539 行均在硬上限內）。

### 驗證 5：零侵入與工作樹潔淨確認
- `D:/pinokio/api/wan.git` 與 `D:/pinokio/api/wan.git/app` 之 `git status --short` 與修改前基線完全一致（零侵入、零 `pip install`）。
- 倉儲根目錄無任何 `verify_wan2gp_*.py` 等臨時驗證腳本殘留。
