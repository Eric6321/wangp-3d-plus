# Phase 7B 驗證報告：零侵入掛載至 Pinokio Wan2GP 與 `app/venv` 實機驗證

- **執行日期**：2026-12-20
- **倉儲根目錄**：`D:/wangp-3d-plus`
- **前置提交（Phase 7A）**：`1204a43` — `docs: phase 7a read-only Wan2GP probe and auto-update zero-intrusion guardrail`（僅本機 commit，未 push）
- **Wan2GP `app/venv` 實機載入驗證（Python 3.11.14 ＋ Gradio 5.29.0）**：**`E2E_PASS`**
- **Playwright 真實 Chromium（含 `/studio_3d` 子路徑）驗證**：**`BROWSER_PASS`**
- **自動更新零侵入驗證**：**`PASS`**（`wan.git` 與 `app/` 追蹤檔零改動、`wgp_config.json` 未觸碰、`app/venv` 未安裝任何套件、薄代理兩檔皆命中 `.gitignore:60:/plugins/wangp-*/`）
- **Phase 7B 狀態**：**`PASS`**（本階段變更尚未 commit 亦未 push，待人工於 Pinokio 啟動 Wan2GP 目視確認後再提交推送）

---

## 1. 執行內容摘要

1. **獨立提交 Phase 7A**：將 `AGENTS.md` 與 `docs/reports/PHASE_7A_WAN2GP_PROBE.md` 建立本機 commit `1204a43`。
2. **補齊成對 VRAM 生命週期鉤子**：於 `plugin_app/job_orchestrator/gpu_mutex.py` 新增 `vram_restore_hook`（確保 `vram_release_hook` 執行後，無論正常完成或例外，`release()` 的 `finally` 必呼叫 `vram_restore_hook` 且不阻止底層鎖釋放），並於 `StudioController.from_config_files()` 透傳，補齊 `tests/test_gpu_mutex.py` 成對與異常恢復測試。
3. **支援 `/studio_3d` 同源子路徑掛載與雙版本 Gradio 相容**：
   - `plugin_app/frontend/static/viewer.html`：靜態資源改採相對路徑 `./viewer.css` 與 `./asset_viewer_bridge.js`。
   - `plugin_app/frontend/static/asset_viewer_bridge.js`：實作 `resolveApiBase()` 自動由 `window.location.pathname` 推導掛載前綴（`/studio_3d/studio/static/viewer.html` → `/studio_3d`），亦支援 `?api_base=` 覆寫。
4. **精準對齊 Wan2GP 官方 `WAN2GPPlugin` API**：
   - 更新 `plugin_info.json` 補齊 `author`, `date`, `wan2gp_version`, `info_card`。
   - 更新 `plugin.py`（184 行薄殼）：使用 `request_component("state")`、成對對接 `shared.utils.process_locks`（`acquire_GPU_ressources` / `release_GPU_ressources`）、使用官方 `register_web_app("/studio_3d", self._create_web_app)` 與 `add_tab(..., component_constructor=self._create_ui)`，並安全封裝可選的 `api_session.submit_task(...)` 3D 生成掛鉤（未就緒誠實回報 `E1001_GENERATION_FAILED`，絕不自動下載權重）。
5. **建立本機 `D:\wangp-3d-plus\configs\runtime_env.yaml`**：由範本複製生成，並驗證已被 `.gitignore:2` 忽略不入版控。
6. **佈署零侵入薄代理至 `D:\pinokio\api\wan.git\app\plugins\wangp-3d-plus\`**：僅放置 2 個極簡檔案，零修改任何受 Git 追蹤檔案。

---

## 2. 薄代理佈署清單與零污染證明

| 佈署檔案路徑 | 行數 | 用途 | `.gitignore` 命中規則 |
| --- | ---: | --- | --- |
| `D:/pinokio/api/wan.git/app/plugins/wangp-3d-plus/plugin.py` | 25 | 將 `D:/wangp-3d-plus` 插入 `sys.path`，以 `importlib.util.spec_from_file_location` 載入並匯出 `WanGP3DStudioPlugin` | `.gitignore:60:/plugins/wangp-*/` |
| `D:/pinokio/api/wan.git/app/plugins/wangp-3d-plus/plugin_info.json` | 16 | Wan2GP Plugin Manager 識別用中繼資訊 | `.gitignore:60:/plugins/wangp-*/` |

> **零污染證明**：對照 Phase 7A 探測前紀錄，`D:\pinokio\api\wan.git` 與 `D:\pinokio\api\wan.git\app` 的 `git status --short` 輸出在佈署前後 **100% 完全一致**（零新增未追蹤檔、零修改任何追蹤檔、`wgp_config.json` 未被修改、`app/venv` 未執行任何 `pip install`）。

---

## 3. 在 Pinokio 啟動 Wan2GP 後一鍵啟用「3D Asset Studio」操作步驟

1. 開啟 Pinokio 並如常啟動 **Wan2GP**（`start.js`）。
2. 於 Wan2GP 網頁介面點選 **Plugin Manager（外掛管理）** 分頁。
3. 在已偵測到的本機外掛清單中找到 **「WanGP 3D Asset Studio」**（目錄 `wangp-3d-plus`），勾選啟用並儲存設定（Wan2GP 會自動寫入已被 `.gitignore:56` 忽略的 `wgp_config.json`）。
4. 依提示重啟 Wan2GP 後，頂部導覽列即會出現 **「3D Asset Studio」** 分頁，且 Three.js 檢視器與 API 會透過官方 `register_web_app("/studio_3d", ...)` 自動同源掛載於 `/studio_3d/studio/...`。
5. 日後點擊 Pinokio **Update** 時，`update.js` 執行的 `git pull` 與 `uv pip install -r requirements.txt` 完全不會與本外掛衝突，也不會清除 `/plugins/wangp-3d-plus/`。

---

## 4. 強制實機驗證紀錄（未刪改原文輸出）

### 驗證 1：自動更新零侵入與 Git 潔淨稽核

**實際執行指令**：
```powershell
git -C "D:/pinokio/api/wan.git" status --short
git -C "D:/pinokio/api/wan.git/app" status --short
git -C "D:/pinokio/api/wan.git/app" check-ignore -v plugins/wangp-3d-plus/plugin.py plugins/wangp-3d-plus/plugin_info.json
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
=== wan.git status ===
 M start.js
?? .vscode/
?? app/
?? wangp-api-service/
=== wan.git/app status ===
?? icons/lora_previews/
?? loras_metadata/
?? patch_triton_fp16.py
?? ~env/
=== check-ignore ===
.gitignore:60:/plugins/wangp-*/	plugins/wangp-3d-plus/plugin.py
.gitignore:60:/plugins/wangp-*/	plugins/wangp-3d-plus/plugin_info.json
```

> 備註：`wan.git` 與 `wan.git/app` 中列出的既有項目皆為使用者於 Phase 7A 探測前即存在的本機狀態，本次 Phase 7B 佈署對兩個倉儲之 `git status` 變動量為 **0**。

---

### 驗證 2：於 Wan2GP 真實 `app/venv`（Python 3.11.14 ＋ Gradio 5.29.0）執行實機外掛載入與掛載驗證

**實際執行指令**：
```powershell
Push-Location "D:\pinokio\api\wan.git\app"
& "D:\pinokio\api\wan.git\app\venv\Scripts\python.exe" "C:\Users\it\.gemini\antigravity\brain\d5ebf0bf-d420-4f9e-8746-bf5d605d0a8f\scratch\verify_wan2gp_venv.py"
Pop-Location
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
sys.executable: D:\pinokio\api\wan.git\app\venv\Scripts\python.exe
Python: 3.11.14 (main, Oct 14 2025, 21:21:22) [MSC v.1944 64 bit (AMD64)]
gradio.__version__: 5.29.0
process_locks.acquire_GPU_ressources callable: True
Discovered wangp-3d-plus: True
****** Memory Management for the GPU Poor (mmgp 5.2.0) - Copyright (c) 2024-2026 DeepBeepMeep ******
[Triton] Using WanGP's Prebuilt CUDA Helper (3.7.1.post27)
Loaded App: WanGP 3D Asset Studio (from wangp-3d-plus)
Loaded plugin: WanGP 3D Asset Studio | class: WanGP3DStudioPlugin | tabs: ['wangp_3d_studio']
Gradio 5.29.0 Tab built cleanly | iframe src verified: /studio_3d/studio/static/viewer.html
Registered web_app path: /studio_3d | routes: ['/docs', '/docs/oauth2-redirect', '/openapi.json', '/redoc']
Static viewer assets via TestClient: ALL HTTP 200
Real GLB served (9,429,592 bytes) | Traversal blocked HTTP 403
OK Wan2GP app/venv real PluginManager + Gradio 5.29.0 + /studio_3d verification PASSED.
```

---

### 驗證 3：開發環境全量單元測試 ＋ 真實伺服器與 Playwright（含 `/studio_3d` 子路徑）E2E

**實際執行指令 3a**：
```powershell
pytest -v -m "not real_blender and not real_unirig and not real_godot and not real_ui and not real_browser"
```

**退出碼**：`0`

**stdout/stderr 原文摘要（86 passed, 6 deselected in 6.49s）**：
```text
============================= test session starts =============================
platform win32 -- Python 3.11.9, pytest-9.2.0, pluggy-1.7.0 -- C:\Users\it\AppData\Local\Programs\Python\Python311\python.exe
cachedir: .pytest_cache
rootdir: D:\wangp-3d-plus
configfile: pyproject.toml
testpaths: tests
plugins: anyio-4.14.2, langsmith-0.10.15
collecting ... collected 92 items / 6 deselected / 86 selected
...
tests/test_frontend_and_plugin.py::TestPluginAndGradioTab::test_plugin_info_json_contract PASSED [ 41%]
tests/test_frontend_and_plugin.py::TestPluginAndGradioTab::test_plugin_shell_standalone_instantiation_web_app_and_vram_hooks PASSED [ 43%]
tests/test_frontend_and_plugin.py::TestPluginAndGradioTab::test_build_studio_tab_constructs_gradio_blocks_and_subpath_iframe PASSED [ 44%]
...
================ 86 passed, 6 deselected, 2 warnings in 6.49s =================
```

**實際執行指令 3b**：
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
[Live E2E] Server ready at http://127.0.0.1:56941
[Live E2E] GET / -> HTTP 200 (89,128 chars)
[Live E2E] GET /studio/static/viewer.html -> HTTP 200 (2,725 bytes)
[Live E2E] GET /studio/static/viewer_state.js -> HTTP 200 (3,646 bytes)
[Live E2E] GET /studio/static/asset_viewer_bridge.js -> HTTP 200 (13,667 bytes)
[Live E2E] GET /studio/static/viewer.css -> HTTP 200 (2,269 bytes)
[Live E2E] GET real GLB -> HTTP 200 (9,429,592 bytes matched)
[Live E2E] Traversal blocked /studio/assets/unit_live_peasant_20261220_d508/../../configs/presets.yaml -> HTTP 404
[Live E2E] Traversal blocked /studio/assets/unit_live_peasant_20261220_d508/%2e%2e%2f%2e%2e%2fconfigs/presets.yaml -> HTTP 403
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
[Browser Test C] /studio_3d subpath | canvas=1 | HUD verts=15871, tris=20872
[Browser Test C] pageerrors=[]
[Browser Test C] console_errors=[]
PASSED

============================== warnings summary ===============================
C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages\anyio\pytest_plugin.py:14
  C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages\anyio\pytest_plugin.py:14: PytestRemovedIn10Warning: _pytest.python.CallSpec2 has been renamed to CallSpec.
  The CallSpec2 alias will be removed in pytest 10.
  Update imports to use CallSpec instead.
  See https://docs.pytest.org/en/stable/deprecations.html#callspec2-renamed
    from _pytest.python import CallSpec2

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
======================== 2 passed, 1 warning in 17.59s ========================
```

---

### 驗證 4：全專案 AST 依賴邊界與單檔行數稽核（含薄代理 `plugin.py`）

**實際執行指令**：
```powershell
python -c "..."
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
OK     25 lines  D:/pinokio/api/wan.git/app/plugins/wangp-3d-plus/plugin.py
OK     35 lines  engine_scripts/blender/manual_edit_helper.py
OK    306 lines  engine_scripts/blender/normalize_rig_for_godot.py
OK    253 lines  engine_scripts/blender/stage2_entry.py
OK     63 lines  engine_scripts/blender/verify_manual_rig.py
OK    261 lines  engine_scripts/godot_sandbox/scripts/lod_inspector.gd
OK    154 lines  engine_scripts/unirig/unirig_worker.py
OK    184 lines  plugin.py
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
OK    228 lines  plugin_app/controller/studio_controller.py
OK     77 lines  plugin_app/core_schemas/__init__.py
OK    149 lines  plugin_app/core_schemas/configs.py
OK     45 lines  plugin_app/core_schemas/enums.py
OK    107 lines  plugin_app/core_schemas/manifest.py
OK     77 lines  plugin_app/core_schemas/preset_loader.py
OK     70 lines  plugin_app/core_schemas/reports.py
OK    144 lines  plugin_app/core_schemas/repository.py
OK     16 lines  plugin_app/frontend/__init__.py
OK    436 lines  plugin_app/frontend/static/asset_viewer_bridge.js
OK    139 lines  plugin_app/frontend/static/viewer_state.js
OK    144 lines  plugin_app/frontend/tab_panels.py
OK    352 lines  plugin_app/frontend/wangp_tab.py
OK     25 lines  plugin_app/job_orchestrator/__init__.py
OK     98 lines  plugin_app/job_orchestrator/gpu_mutex.py
WARN  501 lines  plugin_app/job_orchestrator/orchestrator.py
OK    152 lines  plugin_app/job_orchestrator/state_machine.py
OK    144 lines  plugin_app/job_orchestrator/subprocess_runner.py
OK Phase 7B full-project dependency & line-count audit passed.
```

---

### 驗證 5：`D:/wangp-3d-plus` Git 狀態確認（確認 `configs/runtime_env.yaml` 未被追蹤）

**實際執行指令**：
```powershell
git status --short; git log -n 3 --oneline
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
 M plugin.py
 M plugin_app/controller/studio_controller.py
 M plugin_app/frontend/static/asset_viewer_bridge.js
 M plugin_app/frontend/static/viewer.html
 M plugin_app/job_orchestrator/gpu_mutex.py
 M plugin_info.json
 M tests/test_browser_viewer_e2e.py
 M tests/test_frontend_and_plugin.py
 M tests/test_gpu_mutex.py
1204a43 docs: phase 7a read-only Wan2GP probe and auto-update zero-intrusion guardrail
df53d8b chore(release): add playwright browser e2e, coding standards, AGENTS.md, and README
b7bfc17 feat(ui): phase 6 controller, sse bus, threejs viewer, gradio tab, and wangp plugin shell
```
