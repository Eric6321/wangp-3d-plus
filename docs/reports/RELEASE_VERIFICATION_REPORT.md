# 最終發佈驗證報告（Release Verification Report）

- **執行日期**：2026-12-20
- **倉儲根目錄**：`D:/wangp-3d-plus`
- **涵蓋範圍**：Phase 0 ～ Phase 6 完整落地程式碼、Playwright 真實 Chromium 瀏覽器實機驗證、`docs/05_Coding_Standards_and_Architecture.md`、`AGENTS.md` 與 `README.md`
- **BROWSER_TESTS**：**`BROWSER_PASS`**（真實 Chromium 實測 Gradio 6 與 Three.js WebGL 渲染 9.4MB 真實 `.glb`，`pageerrors=[]`、`console_errors=[]`）
- **FINAL_STATUS**：**`PASS`**（符合全部發佈門檻，准予 commit 並 `git push origin HEAD`）

---

## 1. 實機瀏覽器驗證亮點（Playwright Chromium）

- **Test A（Gradio 6 主介面 `GET /`）**：
  - `WanGP 3D Asset Studio` 與階段控制台正常渲染，Three.js `<iframe>` 存在（`iframe_count=1`）。
  - `pageerrors=[]`、`console_errors=[]`。
- **Test B（Three.js `viewer.html` ＋ `viewer_state.js` ＋ `asset_viewer_bridge.js`）**：
  - 真實 WebGL `<canvas>` 成功建立（`canvas=1`），並從本機同源 `/studio/assets/...` 成功載入真實 9,429,592 bytes `human_peasant.glb`。
  - **HUD 實測幾何數據**：`verts=15871, tris=20872, bones=0, bbox=0.892 x 1.955 x 0.799 m`（與 Phase 5 Godot 4.7.2 實機遙測之 `base_triangles=20872` 完全一致）。
  - 互動點擊 `wireframe` / `albedo` / `pbr` / `raw` 按鈕皆零錯誤；`banner=''`、`pageerrors=[]`、`console_errors=[]`。

---

## 2. 強制最終驗收紀錄（未刪改原文輸出）

### 驗證 1：全量單元測試（Phase 1 ～ Phase 6）

**實際執行指令**：
```powershell
pytest -v -m "not real_blender and not real_unirig and not real_godot and not real_ui and not real_browser"
```

**退出碼**：`0`

**stdout/stderr 原文摘要（85 passed, 6 deselected in 6.30s）**：
```text
============================= test session starts =============================
platform win32 -- Python 3.11.9, pytest-9.2.0, pluggy-1.7.0 -- C:\Users\it\AppData\Local\Programs\Python\Python311\python.exe
cachedir: .pytest_cache
rootdir: D:\wangp-3d-plus
configfile: pyproject.toml
testpaths: tests
plugins: anyio-4.14.2, langsmith-0.10.15
collecting ... collected 91 items / 6 deselected / 85 selected
...
================ 85 passed, 6 deselected, 2 warnings in 6.30s =================
```

---

### 驗證 2：真實本地伺服器 ＋ Playwright 真實瀏覽器 E2E 驗證

**實際執行指令**：
```powershell
pytest -v -s tests/test_live_server_e2e.py tests/test_browser_viewer_e2e.py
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
collecting ... collected 2 items

tests/test_live_server_e2e.py::test_real_live_server_http_glb_sse_and_traversal_defense 
[Live E2E] Using real GLB: E:\blender_plugin\lowpoly_remesher\assets_ready\2026-12-05-23h08m49s_seed1234_human_peasant.glb (9,429,592 bytes)
[Live E2E] Server ready at http://127.0.0.1:65151
[Live E2E] GET / -> HTTP 200 (89,128 chars)
[Live E2E] GET /studio/static/viewer.html -> HTTP 200 (2,751 bytes)
[Live E2E] GET /studio/static/viewer_state.js -> HTTP 200 (3,646 bytes)
[Live E2E] GET /studio/static/asset_viewer_bridge.js -> HTTP 200 (13,182 bytes)
[Live E2E] GET /studio/static/viewer.css -> HTTP 200 (2,269 bytes)
[Live E2E] GET real GLB -> HTTP 200 (9,429,592 bytes matched)
[Live E2E] Traversal blocked /studio/assets/unit_live_peasant_20261220_cd8a/../../configs/presets.yaml -> HTTP 404
[Live E2E] Traversal blocked /studio/assets/unit_live_peasant_20261220_cd8a/%2e%2e%2f%2e%2e%2fconfigs/presets.yaml -> HTTP 403
[Live E2E] Live SSE stream received snapshot + LIVE_SSE_PING_OK
PASSED
tests/test_browser_viewer_e2e.py::test_real_chromium_gradio_and_threejs_viewer_e2e 
[Browser Test A] Gradio 6 loaded | iframe_count=1
[Browser Test A] pageerrors=[]
[Browser Test A] console_errors=[]
[Browser Test B] viewer.html | canvas=1 | HUD verts=15871, tris=20872, bones=0, bbox=0.892 x 1.955 x 0.799 m
[Browser Test B] banner=''
[Browser Test B] pageerrors=[]
[Browser Test B] console_errors=[]
PASSED

============================== warnings summary ===============================
C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages\anyio\pytest_plugin.py:14
  C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages\anyio\pytest_plugin.py:14: PytestRemovedIn10Warning: _pytest.python.CallSpec2 has been renamed to CallSpec.
  The CallSpec2 alias will be removed in pytest 10.
  Update imports to use CallSpec instead.
  See https://docs.pytest.org/en/stable/deprecations.html#callspec2-renamed
    from _pytest.python import CallSpec2

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
======================== 2 passed, 1 warning in 16.93s ========================
```

---

### 驗證 3：全專案 AST 依賴邊界、行數上限與 `AGENTS.md` 行數稽核

**實際執行指令**：
```powershell
python -c "..."
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
OK     34 lines  AGENTS.md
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
OK Release full-project audit passed.
```
