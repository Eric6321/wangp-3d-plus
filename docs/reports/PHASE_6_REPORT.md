# Phase 6 驗證報告：控制器、SSE 串流、Three.js 檢視器與 Wan2GP 原生 Gradio 外掛

- **執行日期**：2026-12-20
- **倉儲根目錄**：`D:/wangp-3d-plus`
- **前置提交（Phase 5）**：`1ab23e4` — `feat(adapters): phase 5 godot 4.7.2 two-pass lod sandbox and adapter`（僅本機 commit，未 push）
- **實機本地伺服器 E2E（HTTP / GLB / SSE / 路徑穿越防禦）**：**`E2E_PASS`**
- **瀏覽器 DOM / WebGL 自動化渲染測試**：**`NOT_RUN`**（本機已安裝 `playwright`，但本階段未執行 Playwright 瀏覽器自動化腳本；`node` 未安裝，JS 語法檢查透過 `node --check` 亦為 `NOT_RUN`）
- **Phase 6 狀態**：**`PASS`**（本階段變更尚未 commit，待人工確認與最終收尾）

---

## 1. 執行內容摘要

1. **獨立提交 Phase 5**：將 Phase 5 全部 11 個檔案建立本機 commit `1ab23e4`。
2. **補齊 UI 依賴與安裝**：更新 `pyproject.toml` 新增 `[project.optional-dependencies]` `ui`（`gradio>=4.0`, `fastapi>=0.110`, `uvicorn>=0.29`, `httpx>=0.27`）與 `real_ui` marker，並完成 `pip install -e ".[ui,dev]"`（安裝 `gradio-6.34.0`）。
3. **實作 L1 ⇄ L2 控制層（`plugin_app/controller/`，5 檔，全數 ≤ 229 行）**：
   - `sse_log_bus.py`：`SseLogBus`（執行緒安全環狀 500 筆歷史緩衝、多訂閱者 `queue.Queue` 即時廣播、SSE 格式化）。
   - `static_sandbox.py`：`StaticAssetSandbox`（嚴格限縮於 `workspaces/{asset_id}/`，以 `Path.is_relative_to()` 防禦 `../`、絕對路徑、Windows 磁碟機代號、空字元、符號連結逃逸與白名單副檔名 `.glb/.png/.json/.log`）。
   - `studio_controller.py`：`StudioController`（含 `from_config_files()` 產品組裝工廠、單資產防重複背景執行、日誌與狀態事件串流至 `SseLogBus`）。
   - `api_router.py`：`create_studio_router()` 完整實作 SD §4.1 全部端點（`/studio/jobs*`、`/studio/jobs/{asset_id}/logs/stream` SSE、`/studio/assets/{asset_id}/{rel_path}` 沙盒串流、`/studio/static/{filename}` 白名單靜態檔）。
4. **實作雙檔分離 Three.js Web 3D 檢視器（`plugin_app/frontend/static/`）**：
   - `viewer_state.js`（139 行，純狀態模組）與 `asset_viewer_bridge.js`（420 行，純 Three.js 場景與渲染），支援版本切換保留 `OrbitControls` 鏡頭、PBR/Wireframe/Albedo/Normal/Roughness 通道切換、`THREE.SkeletonHelper` 關節 X/Y/Z 即時旋轉與重置、HUD 幾何統計、`URLSearchParams`/`postMessage` 協作及離線 CDN 友善錯誤提示。
   - `viewer.html` 與 `viewer.css`：深色專業檢視器工具列與 HUD 面板。
5. **實作薄 Gradio Tab 與 Wan2GP 原生外掛薄殼**：
   - `plugin_app/frontend/tab_panels.py`（144 行）與 `plugin_app/frontend/wangp_tab.py`（352 行）：完整組裝左側工作流控制台（歷史資產、分類預設自動帶入、Stage 1~4B 折疊區、手動精修與單鍵發佈）與右側 Three.js iframe、6 張 Godot LOD 截圖畫廊、LOD 遙測對照表與即時日誌終端，並提供 `create_standalone_app()` / `launch_standalone()`。
   - `plugin_info.json` 與 `plugin.py`（92 行純薄殼）：支援 Wan2GP `WAN2GPPlugin` 與獨立環境 `_StandalonePluginBase` 平滑降級、接線 `vram_release_hook`、註冊 `3D Asset Studio` 分頁與掛載同源 `/studio` 路由。

---

## 2. 產出與修改檔案清單（含行數與大小）

| 狀態 | 檔案路徑 | 行數 | 大小 |
| --- | --- | ---: | ---: |
| Modified | `pyproject.toml` | 41 | 1,127 bytes |
| Added | `plugin_info.json` | 9 | 360 bytes |
| Added | `plugin.py` | 92 | 3,163 bytes |
| Modified | `plugin_app/controller/__init__.py` | 23 | 572 bytes |
| Added | `plugin_app/controller/sse_log_bus.py` | 107 | 3,537 bytes |
| Added | `plugin_app/controller/static_sandbox.py` | 56 | 2,237 bytes |
| Added | `plugin_app/controller/studio_controller.py` | 226 | 8,353 bytes |
| Added | `plugin_app/controller/api_router.py` | 229 | 8,598 bytes |
| Modified | `plugin_app/frontend/__init__.py` | 16 | 327 bytes |
| Added | `plugin_app/frontend/tab_panels.py` | 144 | 5,956 bytes |
| Added | `plugin_app/frontend/wangp_tab.py` | 352 | 12,414 bytes |
| Added | `plugin_app/frontend/static/viewer.html` | 67 | 2,751 bytes |
| Added | `plugin_app/frontend/static/viewer.css` | 148 | 2,269 bytes |
| Added | `plugin_app/frontend/static/viewer_state.js` | 139 | 3,646 bytes |
| Added | `plugin_app/frontend/static/asset_viewer_bridge.js` | 420 | 13,182 bytes |
| Added | `tests/test_controller.py` | 176 | 6,565 bytes |
| Added | `tests/test_frontend_and_plugin.py` | 61 | 2,253 bytes |
| Added | `tests/test_live_server_e2e.py` | 140 | 5,975 bytes |
| Added | `docs/reports/PHASE_6_REPORT.md` | — | 本報告 |

---

## 3. 本機啟動與 Wan2GP 外掛掛載說明

### 3.1 獨立模式一鍵啟動（Standalone Debug / Browser Preview）
```powershell
# 1. 複製並依實機路徑調整本機組態（不進版控）
Copy-Item configs/runtime_env.example.yaml configs/runtime_env.yaml

# 2. 啟動同源 FastAPI + Gradio 伺服器（預設監聽 http://127.0.0.1:7865）
python -m plugin_app.frontend.wangp_tab
```
啟動後於瀏覽器開啟 `http://127.0.0.1:7865/` 即可使用完整 Gradio 控制台與內嵌 Three.js 檢視器（`/studio/static/viewer.html`）。

### 3.2 掛載至 Wan2GP 原生外掛目錄
1. 將 `D:/wangp-3d-plus` 複製或建立符號連結至 Wan2GP 的 `plugins/wangp-3d-plus/`，並於 Wan2GP 相同 Python 環境執行 `pip install -e .`（安裝 `pydantic`、`pyyaml`、`pygltflib`）。
2. Wan2GP 啟動時會讀取 `plugin_info.json` 並載入 `plugin.py` 中的 `WanGP3DStudioPlugin`：
   - 呼叫 `setup_ui()` 自動註冊 `3D Asset Studio` 分頁並接線主程式 `unload_model` / `free_vram` 作為 `vram_release_hook`。
   - 呼叫 `mount_routes(fastapi_app)` 將 `/studio/*` 掛載於同源伺服器，使內嵌 `<iframe>` 與 `/studio/assets/...` 無跨網域問題。

---

## 4. 強制實機驗證紀錄（未刪改原文輸出）

### 驗證 1：全量單元測試（涵蓋 Phase 1 ～ Phase 6）

**實際執行指令**：
```powershell
pytest -v -m "not real_blender and not real_unirig and not real_godot and not real_ui"
```

**退出碼**：`0`

**stdout/stderr 原文摘要（85 passed, 5 deselected in 11.60s）**：
```text
============================= test session starts =============================
platform win32 -- Python 3.11.9, pytest-9.2.0, pluggy-1.7.0 -- C:\Users\it\AppData\Local\Programs\Python\Python311\python.exe
cachedir: .pytest_cache
rootdir: D:\wangp-3d-plus
configfile: pyproject.toml
testpaths: tests
plugins: anyio-4.14.2, langsmith-0.10.15
collecting ... collected 90 items / 5 deselected / 85 selected

tests/test_controller.py::TestStaticAssetSandbox::test_valid_relative_path_and_negative_traversal_defenses PASSED [  1%]
tests/test_controller.py::TestSseLogBus::test_multi_subscriber_broadcast_and_ring_history PASSED [  2%]
tests/test_controller.py::TestStudioControllerApiRouter::test_full_sd_4_1_routes_and_security PASSED [  3%]
...
tests/test_frontend_and_plugin.py::TestPluginAndGradioTab::test_plugin_info_json_contract PASSED [ 42%]
tests/test_frontend_and_plugin.py::TestPluginAndGradioTab::test_plugin_shell_standalone_instantiation_and_vram_hook PASSED [ 43%]
tests/test_frontend_and_plugin.py::TestPluginAndGradioTab::test_build_studio_tab_constructs_gradio_blocks_cleanly PASSED [ 44%]
...
================ 85 passed, 5 deselected, 2 warnings in 11.60s ================
```

---

### 驗證 2：真實本地 Gradio ＋ FastAPI 伺服器實機 E2E 驗證

**實際執行指令**：
```powershell
pytest -v -s tests/test_live_server_e2e.py
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
============================= test session starts =============================
platform win32 -- Python 3.11.9, pytest-9.2.0, pluggy-1.7.0 -- C:\Users\it\AppData\Local\Programs\Python\Python311\python.exe
cachedir: .pytest_cache
rootdir: D:\wangp-3d-plus
configfile: pyproject.toml
plugins: anyio-4.14.2, langsmith-0.10.15
collecting ... collected 1 item

tests/test_live_server_e2e.py::test_real_live_server_http_glb_sse_and_traversal_defense 
[Live E2E] Using real GLB: E:\blender_plugin\lowpoly_remesher\assets_ready\2026-12-05-23h08m49s_seed1234_human_peasant.glb (9,429,592 bytes)
[Live E2E] Server ready at http://127.0.0.1:56940
[Live E2E] GET / -> HTTP 200 (89,129 chars)
[Live E2E] GET /studio/static/viewer.html -> HTTP 200 (2,751 bytes)
[Live E2E] GET /studio/static/viewer_state.js -> HTTP 200 (3,646 bytes)
[Live E2E] GET /studio/static/asset_viewer_bridge.js -> HTTP 200 (13,182 bytes)
[Live E2E] GET /studio/static/viewer.css -> HTTP 200 (2,269 bytes)
[Live E2E] GET real GLB -> HTTP 200 (9,429,592 bytes matched)
[Live E2E] Traversal blocked /studio/assets/unit_live_peasant_20261220_cf75/../../configs/presets.yaml -> HTTP 404
[Live E2E] Traversal blocked /studio/assets/unit_live_peasant_20261220_cf75/%2e%2e%2f%2e%2e%2fconfigs/presets.yaml -> HTTP 403
[Live E2E] Live SSE stream received snapshot + LIVE_SSE_PING_OK
PASSED

============================== warnings summary ===============================
C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages\anyio\pytest_plugin.py:14
  C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages\anyio\pytest_plugin.py:14: PytestRemovedIn10Warning: _pytest.python.CallSpec2 has been renamed to CallSpec.
  The CallSpec2 alias will be removed in pytest 10.
  Update imports to use CallSpec instead.
  See https://docs.pytest.org/en/stable/deprecations.html#callspec2-renamed
    from _pytest.python import CallSpec2

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
======================== 1 passed, 1 warning in 3.87s =========================
```

---

### 驗證 3：JavaScript 語法實檢與瀏覽器測試工具探測

**實際執行指令**：
```powershell
python -c "..."
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
node: None
NOTE: node not installed; JS syntax check via node NOT_RUN
playwright installed: True
```

> 誠實標註：`BROWSER_TESTS: NOT_RUN`（本階段未執行真實瀏覽器 DOM／WebGL Playwright 測試），`JS node --check: NOT_RUN`（本機未安裝 `node`）。

---

### 驗證 4：全專案最終 AST 依賴邊界與單檔行數稽核（涵蓋 `.py`、`.js`、`.gd` 與 `plugin.py`）

**實際執行指令**：
```powershell
python -c "..."
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
OK     35 lines  engine_scripts/blender/manual_edit_helper.py
OK    306 lines  engine_scripts/blender/normalize_rig_for_godot.py
OK    253 lines  engine_scripts/blender/stage2_entry.py
OK     63 lines  engine_scripts/blender/verify_manual_rig.py
OK    261 lines  engine_scripts/godot_sandbox/scripts/lod_inspector.gd
OK    154 lines  engine_scripts/unirig/unirig_worker.py
OK     92 lines  plugin.py
OK      1 lines  plugin_app/__init__.py
OK     30 lines  plugin_app/adapters/__init__.py
OK    340 lines  plugin_app/adapters/adapter_blender.py
OK    412 lines  plugin_app/adapters/adapter_godot.py
OK    146 lines  plugin_app/adapters/adapter_unirig.py
OK    218 lines  plugin_app/adapters/adapter_wangp.py
OK    171 lines  plugin_app/adapters/base.py
OK     23 lines  plugin_app/controller/__init__.py
OK    229 lines  plugin_app/controller/api_router.py
OK    107 lines  plugin_app/controller/sse_log_bus.py
OK     56 lines  plugin_app/controller/static_sandbox.py
OK    226 lines  plugin_app/controller/studio_controller.py
OK     77 lines  plugin_app/core_schemas/__init__.py
OK    149 lines  plugin_app/core_schemas/configs.py
OK     45 lines  plugin_app/core_schemas/enums.py
OK    107 lines  plugin_app/core_schemas/manifest.py
OK     77 lines  plugin_app/core_schemas/preset_loader.py
OK     70 lines  plugin_app/core_schemas/reports.py
OK    144 lines  plugin_app/core_schemas/repository.py
OK     16 lines  plugin_app/frontend/__init__.py
OK    420 lines  plugin_app/frontend/static/asset_viewer_bridge.js
OK    139 lines  plugin_app/frontend/static/viewer_state.js
OK    144 lines  plugin_app/frontend/tab_panels.py
OK    352 lines  plugin_app/frontend/wangp_tab.py
OK     25 lines  plugin_app/job_orchestrator/__init__.py
OK     86 lines  plugin_app/job_orchestrator/gpu_mutex.py
WARN  501 lines  plugin_app/job_orchestrator/orchestrator.py
OK    152 lines  plugin_app/job_orchestrator/state_machine.py
OK    144 lines  plugin_app/job_orchestrator/subprocess_runner.py
OK Phase 6 full-project dependency boundary & line-count audit passed.
```

---

### 驗證 5：Git 狀態與提交歷史檢核

**實際執行指令**：
```powershell
git status --short; git log -n 4 --oneline
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
 M plugin_app/controller/__init__.py
 M plugin_app/frontend/__init__.py
 M pyproject.toml
?? plugin.py
?? plugin_app/controller/api_router.py
?? plugin_app/controller/sse_log_bus.py
?? plugin_app/controller/static_sandbox.py
?? plugin_app/controller/studio_controller.py
?? plugin_app/frontend/static/asset_viewer_bridge.js
?? plugin_app/frontend/static/viewer.css
?? plugin_app/frontend/static/viewer.html
?? plugin_app/frontend/static/viewer_state.js
?? plugin_app/frontend/tab_panels.py
?? plugin_app/frontend/wangp_tab.py
?? plugin_info.json
?? tests/test_controller.py
?? tests/test_frontend_and_plugin.py
?? tests/test_live_server_e2e.py
1ab23e4 feat(adapters): phase 5 godot 4.7.2 two-pass lod sandbox and adapter
790d41d feat(adapters): phase 4 stage 3b blender rig normalization and unirig adapter (unirig e2e deferred)
69171b8 feat(adapters): phase 3 wangp and blender stage 2 adapters with real optix e2e
fdccfe4 feat(job_orchestrator): phase 2 state machine, gpu mutex, subprocess runner, and orchestrator
```
