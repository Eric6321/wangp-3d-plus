# Phase 5 驗證報告：模組 6 — `adapter_godot` 與 Godot 4.7.2 實機 LOD 驗收沙盒

- **執行日期**：2026-12-20
- **倉儲根目錄**：`D:/wangp-3d-plus`
- **前置提交（Phase 4）**：`790d41d` — `feat(adapters): phase 4 stage 3b blender rig normalization and unirig adapter (unirig e2e deferred)`（僅本機 commit，未 push）
- **Godot 4.7.2 實機版本**：`4.7.2.stable.official.ed1daf0bf`（`D:/Godot_v4.7.2-stable_win64/Godot_v4.7.2-stable_win64_console.exe`）
- **Phase 5 狀態**：**`PASS`**（本階段變更尚未 commit，待人工確認後再推進 Phase 6）

---

## 1. 執行內容摘要

1. **獨立提交 Phase 4**：將 Phase 4 全部 11 個檔案建立本機 commit `790d41d`。
2. **對齊本機 Godot 4.7.2 Console 路徑**：更新 `configs/runtime_env.example.yaml` 的 `paths.godot_exe` 為 `D:/Godot_v4.7.2-stable_win64/Godot_v4.7.2-stable_win64_console.exe` 並加註 Windows 子程序使用 `_console.exe` 之原因。
3. **建置專用 Godot 4.7.2 Forward+ 驗證沙盒（`engine_scripts/godot_sandbox/`）**：
   - `project.godot`：`config_version=5`、`4.7`、`forward_plus`，零外掛乾淨啟動。
   - `scenes/lod_inspector.tscn`：`WorldEnvironment`（`ProceduralSkyMaterial`）＋ 主光／補光 `DirectionalLight3D`（`shadow_enabled = false`，避免陰影 Pass 重複計入面數）＋ `Camera3D` ＋ `ModelRoot`，無額外地板或參考網格。
   - `scripts/lod_inspector.gd`：解析 `--glb`/`--out`/`--slug`/`--distances`/`--lod-threshold`，載入 Pass 1 編譯後的 `PackedScene`，逐距離切換 `DEBUG_DRAW_DISABLED`（著色）與 `DEBUG_DRAW_WIREFRAME`（線框）擷取 6 張非黑 PNG，透過 `RenderingServer.RENDERING_INFO_TOTAL_PRIMITIVES_IN_FRAME` 遙測實機繪製三角面數，寫出 `lod_report.json` 並乾淨釋放節點退出。
4. **實作模組 6（`GodotAdapter`）**：`plugin_app/adapters/adapter_godot.py` 完成快取清理、Pass 1 無頭 `--import` 錯誤／記憶體洩漏日誌解析（`E4001_GODOT_IMPORT_FAIL`）、Pass 2 離屏 Forward+ 截圖與 PNG 檔頭驗證（`E4002_CAPTURE_MISSING_PNG`）、LOD 單調遞減驗證（`E4003_LOD_NOT_REDUCING`）與 `publish_to_project()`（依範本生成無殘留佔位符之 `.glb.import`）。
5. **完成單元測試（79/79）與真實 Godot 4.7.2 兩段式實機 E2E（29.03s）**，全程未觸碰 `D:/game_center/wc4`，並於 `.gitignore` 驗證 `engine_scripts/godot_sandbox/.godot/` 正確忽略。

---

## 2. 產出與修改檔案清單（含行數與大小）

| 狀態 | 檔案路徑 | 行數 | 大小 |
| --- | --- | ---: | ---: |
| Modified | `configs/runtime_env.example.yaml` | 42 | 2,041 bytes |
| Modified | `pyproject.toml` | 33 | 932 bytes |
| Modified | `plugin_app/adapters/__init__.py` | 30 | 709 bytes |
| Added | `plugin_app/adapters/adapter_godot.py` | 412 | 15,447 bytes |
| Added | `engine_scripts/godot_sandbox/project.godot` | 14 | 357 bytes |
| Added | `engine_scripts/godot_sandbox/scenes/lod_inspector.tscn` | 43 | 1,457 bytes |
| Added | `engine_scripts/godot_sandbox/scripts/lod_inspector.gd` | 261 | 8,000 bytes |
| Added | `engine_scripts/godot_sandbox/scripts/lod_inspector.gd.uid` | 1 | 20 bytes |
| Added | `tests/test_stage4b_godot_adapter.py` | 278 | 11,511 bytes |
| Added | `tests/test_stage4b_real_godot.py` | 171 | 7,067 bytes |
| Added | `docs/reports/PHASE_5_REPORT.md` | — | 本報告 |

---

## 3. 真實 Godot 4.7.2 實機 LOD 遙測與截圖成果

- **受測真實模型（唯讀）**：`E:\blender_plugin\lowpoly_remesher\assets_ready\2026-12-05-23h08m49s_seed1234_human_peasant.glb`（`9,429,592 bytes`）
- **Pass 1（`--headless --import --quit`）**：`0` 錯誤、`0` 記憶體洩漏
- **Pass 2（離屏 Forward+ `-32000,-32000`、`1024x1024`）實機 `lod_report.json` 完整原文**：
```json
{
  "all_captures_non_black": true,
  "base_triangles": 20872,
  "bound_materials": [
    "Mat_Baked"
  ],
  "gate_passed": true,
  "godot_version": "4.7.2",
  "import_errors_count": 0,
  "lod_monotonic_decreasing": true,
  "lod_threshold": 1.0,
  "memory_leaks_count": 0,
  "snapshots": [
    {
      "distance_m": 2.0,
      "reduction_ratio": 0.0,
      "rendered_triangles": 20872,
      "shaded_png_rel": "04_godot_verify/peasant_lod_2m_shaded.png",
      "wireframe_png_rel": "04_godot_verify/peasant_lod_2m_wire.png"
    },
    {
      "distance_m": 15.0,
      "reduction_ratio": 0.5,
      "rendered_triangles": 10436,
      "shaded_png_rel": "04_godot_verify/peasant_lod_15m_shaded.png",
      "wireframe_png_rel": "04_godot_verify/peasant_lod_15m_wire.png"
    },
    {
      "distance_m": 40.0,
      "reduction_ratio": 0.75,
      "rendered_triangles": 5218,
      "shaded_png_rel": "04_godot_verify/peasant_lod_40m_shaded.png",
      "wireframe_png_rel": "04_godot_verify/peasant_lod_40m_wire.png"
    }
  ]
}
```

### 6 張實機 Forward+ 截圖 PNG 檔案大小（皆通過 PNG 魔術位元組與非全黑檢查）

| 距離 | 著色圖（Shaded） | 線框圖（Wireframe） | 實機繪製面數 | 降面率 |
| --- | ---: | ---: | ---: | ---: |
| `2.0m` | `peasant_lod_2m_shaded.png`（362,457 bytes） | `peasant_lod_2m_wire.png`（634,266 bytes） | 20,872 | 0.0% |
| `15.0m` | `peasant_lod_15m_shaded.png`（21,807 bytes） | `peasant_lod_15m_wire.png`（24,872 bytes） | 10,436 | 50.0% |
| `40.0m` | `peasant_lod_40m_shaded.png`（8,463 bytes） | `peasant_lod_40m_wire.png`（8,934 bytes） | 5,218 | 75.0% |

### 負向實機 Pass 1 攔截證據（損毀 `.glb` 位元組）
- **回傳狀態**：`success=False`、`error_code="E4001_GODOT_IMPORT_FAIL"`、`import_errors_count=3`、`memory_leaks_count=0`、`gate_passed=False`（立即中止，未進入 Pass 2）。

---

## 4. 強制實機驗證紀錄（未刪改原文輸出）

### 驗證 1：確認本機 Godot 4.7.2 Console 版本與全量單元測試

**實際執行指令 1a**：
```powershell
& "D:/Godot_v4.7.2-stable_win64/Godot_v4.7.2-stable_win64_console.exe" --version
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
4.7.2.stable.official.ed1daf0bf
```

**實際執行指令 1b**：
```powershell
pytest -v -m "not real_blender and not real_unirig and not real_godot"
```

**退出碼**：`0`

**stdout/stderr 原文摘要（79 passed, 4 deselected in 3.40s）**：
```text
============================= test session starts =============================
platform win32 -- Python 3.11.9, pytest-9.2.0, pluggy-1.7.0 -- C:\Users\it\AppData\Local\Programs\Python\Python311\python.exe
cachedir: .pytest_cache
rootdir: D:\wangp-3d-plus
configfile: pyproject.toml
testpaths: tests
plugins: anyio-4.14.2, langsmith-0.10.15
collecting ... collected 83 items / 4 deselected / 79 selected
...
tests/test_stage4b_godot_adapter.py::TestGodotAdapterUnit::test_pass1_import_error_and_memory_leak_return_e4001 PASSED [ 75%]
tests/test_stage4b_godot_adapter.py::TestGodotAdapterUnit::test_pass2_missing_png_and_black_capture_return_e4002 PASSED [ 77%]
tests/test_stage4b_godot_adapter.py::TestGodotAdapterUnit::test_pass2_non_reducing_lod_returns_e4003 PASSED [ 78%]
tests/test_stage4b_godot_adapter.py::TestGodotAdapterUnit::test_timeout_and_cancel_mapping PASSED [ 79%]
tests/test_stage4b_godot_adapter.py::TestGodotAdapterUnit::test_publish_to_project_renders_templates_for_prop_and_hero PASSED [ 81%]
...
================= 79 passed, 4 deselected, 1 warning in 3.40s =================
```

---

### 驗證 2：執行真實 Godot 4.7.2 兩段式實機 E2E 測試

**實際執行指令**：
```powershell
pytest -v -s tests/test_stage4b_real_godot.py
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

tests/test_stage4b_real_godot.py::test_real_godot_two_pass_lod_publish_and_corrupt_negative 
[Godot E2E] Selected real GLB: E:\blender_plugin\lowpoly_remesher\assets_ready\2026-12-05-23h08m49s_seed1234_human_peasant.glb (9,429,592 bytes)

[Godot E2E] lod_report.json:
{
  "all_captures_non_black": true,
  "base_triangles": 20872,
  "bound_materials": [
    "Mat_Baked"
  ],
  "gate_passed": true,
  "godot_version": "4.7.2",
  "import_errors_count": 0,
  "lod_monotonic_decreasing": true,
  "lod_threshold": 1.0,
  "memory_leaks_count": 0,
  "snapshots": [
    {
      "distance_m": 2.0,
      "reduction_ratio": 0.0,
      "rendered_triangles": 20872,
      "shaded_png_rel": "04_godot_verify/peasant_lod_2m_shaded.png",
      "wireframe_png_rel": "04_godot_verify/peasant_lod_2m_wire.png"
    },
    {
      "distance_m": 15.0,
      "reduction_ratio": 0.5,
      "rendered_triangles": 10436,
      "shaded_png_rel": "04_godot_verify/peasant_lod_15m_shaded.png",
      "wireframe_png_rel": "04_godot_verify/peasant_lod_15m_wire.png"
    },
    {
      "distance_m": 40.0,
      "reduction_ratio": 0.75,
      "rendered_triangles": 5218,
      "shaded_png_rel": "04_godot_verify/peasant_lod_40m_shaded.png",
      "wireframe_png_rel": "04_godot_verify/peasant_lod_40m_wire.png"
    }
  ]
}

[Godot E2E] Captured PNGs:
  04_godot_verify/peasant_lod_2m_shaded.png -> 362,457 bytes
  04_godot_verify/peasant_lod_2m_wire.png -> 634,266 bytes
  04_godot_verify/peasant_lod_15m_shaded.png -> 21,807 bytes
  04_godot_verify/peasant_lod_15m_wire.png -> 24,872 bytes
  04_godot_verify/peasant_lod_40m_shaded.png -> 8,463 bytes
  04_godot_verify/peasant_lod_40m_wire.png -> 8,934 bytes

[Godot E2E] Published cleanly to tmp_path: C:\Users\it\AppData\Local\Temp\pytest-of-it\pytest-156\test_real_godot_two_pass_lod_p0\mock_godot_project\assets\generated\peasant.glb + peasant.glb.import

[Godot E2E Negative] error_code=E4001_GODOT_IMPORT_FAIL, data=godot_version='unknown' import_errors_count=3 memory_leaks_count=0 lod_threshold=1.0 base_triangles=0 bound_materials=[] snapshots=[] lod_monotonic_decreasing=False gate_passed=False
[Godot E2E Negative] Pass 1 log tail:
  
  [   0% ] reimport | Started （重新）匯入素材 (1 steps)
  [   0% ] reimport | 執行重新匯入後續處理作業…
  [ DONE ] reimport
  
  [   0% ] loading_editor_layout | Started 正在載入編輯器 (5 steps)
  [   0% ] loading_editor_layout | 正在載入編輯器佈局…
  [  16% ] loading_editor_layout | 正在載入面板…
  [ DONE ] loading_editor_layout
  
PASSED

============================== warnings summary ===============================
C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages\anyio\pytest_plugin.py:14
  C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages\anyio\pytest_plugin.py:14: PytestRemovedIn10Warning: _pytest.python.CallSpec2 has been renamed to CallSpec.
  The CallSpec2 alias will be removed in pytest 10.
  Update imports to use CallSpec instead.
  See https://docs.pytest.org/en/stable/deprecations.html#callspec2-renamed
    from _pytest.python import CallSpec2

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
======================== 1 passed, 1 warning in 29.03s ========================
```

---

### 驗證 3：全專案 AST 依賴邊界與單檔行數稽核（含 `.py` 與 `.gd`）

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
OK      1 lines  plugin_app/__init__.py
OK     30 lines  plugin_app/adapters/__init__.py
OK    340 lines  plugin_app/adapters/adapter_blender.py
OK    412 lines  plugin_app/adapters/adapter_godot.py
OK    146 lines  plugin_app/adapters/adapter_unirig.py
OK    218 lines  plugin_app/adapters/adapter_wangp.py
OK    171 lines  plugin_app/adapters/base.py
OK      1 lines  plugin_app/controller/__init__.py
OK     77 lines  plugin_app/core_schemas/__init__.py
OK    149 lines  plugin_app/core_schemas/configs.py
OK     45 lines  plugin_app/core_schemas/enums.py
OK    107 lines  plugin_app/core_schemas/manifest.py
OK     77 lines  plugin_app/core_schemas/preset_loader.py
OK     70 lines  plugin_app/core_schemas/reports.py
OK    144 lines  plugin_app/core_schemas/repository.py
OK      1 lines  plugin_app/frontend/__init__.py
OK     25 lines  plugin_app/job_orchestrator/__init__.py
OK     86 lines  plugin_app/job_orchestrator/gpu_mutex.py
WARN  501 lines  plugin_app/job_orchestrator/orchestrator.py
OK    152 lines  plugin_app/job_orchestrator/state_machine.py
OK    144 lines  plugin_app/job_orchestrator/subprocess_runner.py
OK Phase 5 dependency boundary & line-count audit passed.
```

---

### 驗證 4：Git 狀態、歷史與沙盒 `.godot/` 忽略確認

**實際執行指令**：
```powershell
git status --short; git log -n 3 --oneline
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
 M configs/runtime_env.example.yaml
 M plugin_app/adapters/__init__.py
 M pyproject.toml
?? engine_scripts/godot_sandbox/project.godot
?? engine_scripts/godot_sandbox/scenes/lod_inspector.tscn
?? engine_scripts/godot_sandbox/scripts/lod_inspector.gd
?? engine_scripts/godot_sandbox/scripts/lod_inspector.gd.uid
?? plugin_app/adapters/adapter_godot.py
?? tests/test_stage4b_godot_adapter.py
?? tests/test_stage4b_real_godot.py
790d41d feat(adapters): phase 4 stage 3b blender rig normalization and unirig adapter (unirig e2e deferred)
69171b8 feat(adapters): phase 3 wangp and blender stage 2 adapters with real optix e2e
fdccfe4 feat(job_orchestrator): phase 2 state machine, gpu mutex, subprocess runner, and orchestrator
```

> `engine_scripts/godot_sandbox/.godot/` 已由 `.gitignore` 確實排除未出現在 Git 工作樹中；測試已加入 `finally` 自動清理 `staging/` 暫存檔。
