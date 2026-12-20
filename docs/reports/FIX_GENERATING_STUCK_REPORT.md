# 診斷與修復報告：`status=GENERATING` 卡住問題（以 `prop_untitled_20261220_f9a9` 實機現場為據）

- **日期**：2026-12-20
- **倉儲**：`D:/wangp-3d-plus`
- **目標現場**：`D:/wangp-3d-plus/workspaces/prop_untitled_20261220_f9a9`
- **FINAL_STATUS**：`PASS`

---

## 一、現場取證（驗證 1 原文）

### 執行指令
```powershell
python -c "
from pathlib import Path
ws = Path('D:/wangp-3d-plus/workspaces/prop_untitled_20261220_f9a9')
print('WS_EXISTS:', ws.exists())
if ws.exists():
    for p in sorted(ws.rglob('*')):
        if p.is_file():
            print('FILE:', p.relative_to(ws).as_posix(), p.stat().st_size, 'bytes')
    mf = ws / 'asset_manifest.json'
    if mf.exists():
        print('--- asset_manifest.json ---')
        print(mf.read_text(encoding='utf-8'))
    for lf in sorted((ws / 'logs').glob('*')) if (ws / 'logs').exists() else []:
        print(f'--- {lf.name} ---')
        print(lf.read_text(encoding='utf-8', errors='replace')[-2000:])
"
```

### 現場檔案與 `asset_manifest.json` 原文
- 目錄內僅存在單一檔案：`asset_manifest.json`（`1,812 bytes`），`logs/` 目錄下無任何日誌檔。

```json
{
  "schema_version": "1.0",
  "asset_id": "prop_untitled_20261220_f9a9",
  "asset_name": "Untitled",
  "slug": "untitled",
  "category": "prop",
  "status": "FAILED",
  "last_valid_status": "CREATED",
  "stage1_config": {
    "mode": "wangp_generate",
    "prompt": "civic ek9",
    "reference_image_path": null,
    "generator_model": "hunyuan3d_v2",
    "seed": -1,
    "external_source_path": null
  },
  "stage2_config": {
    "preset": "prop",
    "target_faces": 2500,
    "budget_max_triangles": 5500,
    "remesh_engine": "requad",
    "texture_size": 1024,
    "use_optix": true,
    "auto_extrusion": true,
    "ground_to_origin": true,
    "face_negative_y": true
  },
  "stage3_config": {
    "enabled": false,
    "engine": "unirig",
    "seed": 42,
    "preserve_textures": true,
    "auto_normalize_blender": true,
    "export_format": "glb"
  },
  "stage4b_config": {
    "distances_m": [
      2.0,
      12.0,
      35.0
    ],
    "mesh_lod_threshold": 1.0,
    "resolution": [
      1024,
      1024
    ],
    "disable_lod_for_export": false,
    "clean_import_cache": true,
    "import_template": "static_prop.import.tmpl"
  },
  "artifacts": {
    "raw_highpoly_glb": null,
    "lowpoly_baked_glb": null,
    "work_blend": null,
    "rigged_raw_fbx": null,
    "rigged_final_glb": null,
    "published_target_path": null
  },
  "reports": {
    "gate0_raw": null,
    "gate1_optimize": null,
    "gate2_rig": null,
    "gate3_godot_lod": null
  },
  "last_error": {
    "stage": "stage1_generate",
    "error_code": "E1001_GENERATION_FAILED",
    "message": "WanGP 生成例外: Unknown model type: hunyuan3d_v2",
    "log_rel_path": null,
    "occurred_at": "2026-12-20T09:45:20.230364Z"
  },
  "created_at": "2026-12-20T09:45:18.487068Z",
  "updated_at": "2026-12-20T09:45:20.230364Z"
}
```

---

## 二、根因分析（三項同時命中）

1. **根因 1（Wan2GP 模型識別碼不符）**：
   - `Stage1Config.generator_model` 預設值為 `"hunyuan3d_v2"`，但實機查核 `D:/pinokio/api/wan.git/app/defaults/*.json` 後確認 Wan2GP 實際註冊的 3D 模型識別碼為 `hunyuan3d_21_shape`、`hunyuan3d_21_paint`、`pixal3d`、`pixal3d_mv_shape`、`pixal3d_texture`、`qwen35_glb_coder`、`hi3d`、`grog3d`。
   - 導致 `api_session.submit_task` 於 1.7 秒內即拋出 `Unknown model type: hunyuan3d_v2`，後端實際上已於 `09:45:20Z` 將 Manifest 轉為 `FAILED`。
2. **根因 2（Gradio 畫面缺少自動輪詢刷新 ＋ 失敗未寫入 `logs/` 與 `SseLogBus`）**：
   - `plugin_app/frontend/wangp_tab.py` 未配置 `gr.Timer` 自動刷新，使用者點擊「建立並執行」當下收到背景剛啟動時的 `status=GENERATING`，即使後端 1.7 秒後已轉為 `FAILED`，UI 的 `status_box` 與 `log_console` 仍停留在舊畫面，造成視覺上「永遠卡在 `GENERATING`」。
   - 同時 `PipelineOrchestrator._record_failure()` 在 `log_path is None` 時未落盤 `logs/{stage}.log`，且 `StudioController.run_job_async()` 未把 `last_error` 寫回 `SseLogBus`，導致 `logs/` 空無一物、日誌框看不到錯誤。
3. **根因 3（Stage 1 `wangp_generate` 與外部 GPU 鎖自我死鎖風險）**：
   - 原本 Stage 1 `wangp_generate` 進入 `self.gpu_lock.hold(...)` 時會觸發 `vram_release_hook`（即 Wan2GP 的 `acquire_GPU_ressources`）。一旦模型識別碼修正且真正進入 Wan2GP 佇列排程，搶佔主程式 GPU 鎖會導致 Wan2GP 自身佇列自我死鎖。

---

## 三、根治修復清單

| 檔案 | 行數 | 修改內容 |
| --- | ---: | --- |
| `plugin_app/job_orchestrator/gpu_mutex.py` | 105 | `acquire()` 與 `hold()` 新增 `release_external_vram: bool = True`。設為 `False` 時僅持有本機 `threading.Lock` 阻擋外部子程序併發，不呼叫 `vram_release_hook` / `vram_restore_hook`。 |
| `plugin_app/job_orchestrator/orchestrator.py` | 515 | Stage 1 `wangp_generate` 改用 `release_external_vram=False`；`_execute_single_stage` 捕捉未預期例外時主動寫入 `on_log`；`_record_failure` 在 `log_path is None` 時自動補寫 `logs/{stage}.log` 並填寫 `log_rel_path`。 |
| `plugin_app/controller/studio_controller.py` | 253 | `run_job_async()` 於任務失敗時推送 `last_error` 至 `SseLogBus`；外層新增最高層 `except Exception` 兜底，確保任何未預期例外都會將卡在執行中狀態（`GENERATING`/`OPTIMIZING`/`RIGGING`/`VERIFYING_LOD`）的 Manifest 原子轉為 `FAILED` 並落盤錯誤紀錄。 |
| `plugin.py` | 207 | `_generate_with_wan2gp()` 補上舊名對映（`hunyuan3d_v2` / `hunyuan3d_21` → `hunyuan3d_21_shape`）、前置檢查 Prompt／參考圖非空並提供明確操作指引、加入 `cancel_event` 輪詢中斷與 `on_log` 進度回報。 |
| `plugin_app/frontend/wangp_tab.py` | 384 | `on_create_and_run` 加入前置輸入檢核（缺路徑或空 Prompt 立即提示，不建立空任務）；新增 `gr.Timer(value=2.0, active=True)`（`components["poll_timer"]`）定時刷新 `status_box`（含 `last_error`）與 `log_console`，相容 Gradio 5.29.0 與 6.x。 |
| `tests/test_gpu_mutex.py` | 127 | 新增 `test_release_external_vram_false_skips_host_hooks` 回歸測試。 |
| `tests/test_orchestrator.py` | 369 | 新增 `test_stage1_wangp_generate_skips_external_vram_hook_while_stage2_to_4b_pair_hooks` 與 `test_unhandled_hook_exception_transitions_to_failed_with_log_never_stuck` 回歸測試。 |

---

## 四、強制實機驗證紀錄（未刪改原文）

### 驗證 2：Wan2GP 真實 `app/venv`（Python 3.11.14 ＋ Gradio 5.29.0）
執行指令：
```powershell
D:/pinokio/api/wan.git/app/venv/Scripts/python.exe C:/Users/it/.gemini/antigravity/brain/d5ebf0bf-d420-4f9e-8746-bf5d605d0a8f/scratch/verify_wan2gp_fix.py
```
（`cwd=D:/pinokio/api/wan.git/app`，`exit code = 0`）
```text
sys.executable: D:\pinokio\api\wan.git\app\venv\Scripts\python.exe
gradio.__version__: 5.29.0
****** Memory Management for the GPU Poor (mmgp 5.2.0) - Copyright (c) 2024-2026 DeepBeepMeep ******
[Triton] Using WanGP's Prebuilt CUDA Helper (3.7.1.post27)
Loaded App: WanGP 3D Asset Studio (from wangp-3d-plus)
OK Gradio 5.29.0 Tab + gr.Timer(2.0s) built cleanly
OK wangp_generate fast-fail: status=FAILED | err=E1001_GENERATION_FAILED
OK external_import real GLB: status=GENERATED | tris=20872 | log_lines=2
OK Wan2GP app/venv fix verification PASSED.
```

### 驗證 3a：開發環境全量單元測試
執行指令：
```powershell
pytest -v -m "not real_blender and not real_unirig and not real_godot and not real_ui and not real_browser"
```
結果：**`89 passed, 6 deselected in 7.19s`**（exit code = 0）。

### 驗證 3b：真實本地伺服器 ＋ Playwright Chromium 瀏覽器 E2E
執行指令：
```powershell
pytest -v -s tests/test_live_server_e2e.py tests/test_browser_viewer_e2e.py
```
（exit code = 0）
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
[Live E2E] Server ready at http://127.0.0.1:49730
[Live E2E] GET / -> HTTP 200 (91,556 chars)
[Live E2E] GET /studio/static/viewer.html -> HTTP 200 (2,725 bytes)
[Live E2E] GET /studio/static/viewer_state.js -> HTTP 200 (3,646 bytes)
[Live E2E] GET /studio/static/asset_viewer_bridge.js -> HTTP 200 (13,667 bytes)
[Live E2E] GET /studio/static/viewer.css -> HTTP 200 (2,269 bytes)
[Live E2E] GET real GLB -> HTTP 200 (9,429,592 bytes matched)
[Live E2E] Traversal blocked /studio/assets/unit_live_peasant_20261220_dac9/../../configs/presets.yaml -> HTTP 404
[Live E2E] Traversal blocked /studio/assets/unit_live_peasant_20261220_dac9/%2e%2e%2f%2e%2e%2fconfigs/presets.yaml -> HTTP 403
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

======================= 2 passed, 29 warnings in 20.83s =======================
```

### 驗證 4：AST 單向依賴稽核、行數上限與 `wan.git` 零侵入檢查
- 全專案 37 個 `.py` / `.js` / `.gd`（含薄代理 `D:/pinokio/api/wan.git/app/plugins/wangp-3d-plus/plugin.py`，25 行）：**0 違規匯入**、全數 `<= 650` 行硬上限（`orchestrator.py` 為 515 行 WARN，低於硬上限）。
- `D:/pinokio/api/wan.git` 與 `D:/pinokio/api/wan.git/app` 之 `git status --short` 與 Phase 7A 探測前基線完全一致，**未修改任何受追蹤檔案，未執行任何 `pip install` 至 `app/venv`**。

---

## 五、未解決事項與下一步
- 本次修復與 Phase 7B 變更均保留於工作樹（**尚未 commit / push**）。
- 請重新啟動 Pinokio Wan2GP 並重測：
  1. 測試 `external_import` 匯入既有 `.glb`，確認狀態自動由 `GENERATING` 刷新為 `GENERATED` 且日誌即時回顯。
  2. 測試 `wangp_generate`（將自動對映 `hunyuan3d_21_shape`），確認不再因模型名報錯或自我死鎖；若缺少權重或參數則 2 秒內於狀態列與日誌框即時顯示 `FAILED` 原因。
