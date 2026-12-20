# Phase 4 驗證報告：模組 5 — `adapter_unirig` 與 Stage 3b Blender 骨架標準化

- **執行日期**：2026-12-20
- **倉儲根目錄**：`D:/wangp-3d-plus`
- **前置提交（Phase 3）**：`69171b8` — `feat(adapters): phase 3 wangp and blender stage 2 adapters with real optix e2e`（僅本機 commit，未 push）
- **Stage 3b 實機 Blender 4.2.1 驗證**：**`E2E_PASS`**
- **Stage 3a 實機 UniRig 驗證**：**`BLOCKED`**（本機尚未安裝 UniRig Python 3.11 CUDA venv 與模型倉儲）
- **Phase 4 總體狀態**：**`BLOCKED`**（本階段變更尚未 commit；全部單元測試 74/74 與真實 Blender 4.2.1 Stage 3b 實機 E2E 全數通過，僅因本機缺少 UniRig 執行環境而阻斷實機 UniRig 推論）

---

## 1. 執行內容摘要

1. **獨立提交 Phase 3**：將 Phase 3 全部 11 個檔案建立本機 commit `69171b8`。
2. **本機 UniRig 與 Godot 4 唯讀探測**：
   - **Godot 4.7.2 已定位（供 Phase 5 使用）**：`D:\Godot_v4.7.2-stable_win64\Godot_v4.7.2-stable_win64.exe` 與 `Godot_v4.7.2-stable_win64_console.exe`。
   - **UniRig 尚未安裝**：`E:\ai_envs\unirig_py311\Scripts\python.exe` 與 `E:\ai_models\UniRig` 均不存在，且 `C:/`、`D:/`、`E:/` 淺層工具目錄中亦無 UniRig 倉儲或虛擬環境。
3. **實作 Stage 3b Blender 無頭腳本**：
   - `engine_scripts/blender/normalize_rig_for_godot.py`：支援 FBX/GLB 匯入、從 `baked.glb` 獨立暫存集合提取並回補 PBR 貼圖、排除 Blender glTF importer 建立的 `glTF_not_exported` 骨頭形狀輔助網格、修正負縮放、計算 Gate 2 全部指標並輸出純變形骨 `+Y Up` `.glb` 與 `rig_report.json`（exit code `0`/`2`/`1`）。
   - `engine_scripts/blender/verify_manual_rig.py`：重用同一 Gate 2 檢核邏輯，強制標記 `is_manual_edited=True` 驗收人工精修 `.glb`。
4. **完成 `BlenderAdapter` Stage 3b 正式接線**：實作 `normalize_rigged_asset()` 與 `verify_manual_rig_glb()`，精準對映 `E3002_EMPTY_SKELETON`、`E3003_RIG_NORMALIZE_GATE2_FAIL`、`E2001_BLENDER_CRASH`、`E9001_STAGE_TIMEOUT`、`E9002_USER_CANCELLED`（總行數 340 行，遠低於 500 軟警戒）。
5. **實作模組 5（`UniRigAdapter` ＋ `unirig_worker.py`）**：
   - `engine_scripts/unirig/unirig_worker.py`：封裝獨立 Python 3.11 CUDA venv 兩階段推論（骨架 → 蒙皮 → 合併輸出 `output_fbx`）與 `[UNIRIG_CUDA_OOM]` 偵測。
   - `plugin_app/adapters/adapter_unirig.py`：啟動前檢核 venv 與 repo 存在性（缺失即快速誠實失敗，不造假檔），對映 `E3001_UNIRIG_CUDA_OOM`、`E3002_EMPTY_SKELETON`、`E9001`、`E9002`。
6. **實機修正紀錄**：真實 Blender 4.2.1 重匯入已綁定 `.glb` 時發現 Blender glTF importer 會在 `glTF_not_exported` 集合內建立無權重的骨頭顯示形狀網格導致 `unskinned_vertex_ratio` 誤報；已於 `_collect_scene_objects()` 精準排除 `glTF_not_exported` 集合並完成實機重測通過。

---

## 2. 產出與修改檔案清單（含行數與大小）

| 狀態 | 檔案路徑 | 行數 | 大小 |
| --- | --- | ---: | ---: |
| Modified | `pyproject.toml` | 32 | 845 bytes |
| Modified | `plugin_app/adapters/__init__.py` | 28 | 649 bytes |
| Modified | `plugin_app/adapters/adapter_blender.py` | 340 | 12,495 bytes |
| Added | `plugin_app/adapters/adapter_unirig.py` | 146 | 5,096 bytes |
| Added | `engine_scripts/blender/normalize_rig_for_godot.py` | 306 | 10,550 bytes |
| Added | `engine_scripts/blender/verify_manual_rig.py` | 63 | 1,943 bytes |
| Added | `engine_scripts/unirig/unirig_worker.py` | 154 | 4,723 bytes |
| Added | `tests/test_stage3_unirig_adapter.py` | 232 | 8,218 bytes |
| Added | `tests/test_stage3_real_blender_rig.py` | 273 | 9,702 bytes |
| Added | `tests/test_stage3_real_unirig.py` | 59 | 2,286 bytes |
| Added | `docs/reports/PHASE_4_REPORT.md` | — | 本報告 |

---

## 3. 實機 Blender 4.2.1 Stage 3b 產出報告原文

- **產出標準化綁定模型大小**：`test_rigged.glb` = **5,568 bytes**（成功自 `baked.glb` 回補 PBR 貼圖並匯出純變形骨 `+Y Up` `.glb`）

### 3.1 正向標準化（`rig_report.json`）
```json
{
  "engine_used": "unirig",
  "seed_used": 42,
  "bone_count": 3,
  "root_bone_names": [
    "Root"
  ],
  "has_cyclic_hierarchy": false,
  "has_negative_scale": false,
  "unskinned_vertex_ratio": 0.0,
  "textures_preserved": true,
  "is_manual_edited": false,
  "gate_passed": true,
  "warnings": []
}
```

### 3.2 人工精修重檢（`rig_report_manual.json`）
```json
{
  "engine_used": "manual_blender",
  "seed_used": 0,
  "bone_count": 3,
  "root_bone_names": [
    "Root"
  ],
  "has_cyclic_hierarchy": false,
  "has_negative_scale": false,
  "unskinned_vertex_ratio": 0.0,
  "textures_preserved": true,
  "is_manual_edited": true,
  "gate_passed": true,
  "warnings": []
}
```

### 3.3 負向 0 骨骼攔截（`rig_report_unrigged.json` → `E3002_EMPTY_SKELETON`）
```json
{
  "engine_used": "manual_blender",
  "seed_used": 0,
  "bone_count": 0,
  "root_bone_names": [],
  "has_cyclic_hierarchy": false,
  "has_negative_scale": false,
  "unskinned_vertex_ratio": 1.0,
  "textures_preserved": true,
  "is_manual_edited": true,
  "gate_passed": false,
  "warnings": [
    "no deform bones found in armature",
    "no root deform bone found",
    "unskinned_vertex_ratio (1.0000) exceeds 0.05"
  ]
}
```

---

## 4. 強制實機驗證紀錄（未刪改原文輸出）

### 驗證 1：本機 UniRig 與 Godot 4 路徑唯讀探測

**實際執行指令**：
```powershell
python -c @"
import shutil
from pathlib import Path

print('where godot:', shutil.which('godot') or shutil.which('godot4'))
candidates = [
    Path('E:/ai_envs/unirig_py311/Scripts/python.exe'),
    Path('E:/ai_models/UniRig'),
    Path('E:/tools/Godot_v4.7.2/Godot_v4.7.2-stable_win64.exe'),
]
for c in candidates:
    print(('EXISTS' if c.exists() else 'MISS  '), c)

for drive in ['C:/', 'D:/', 'E:/']:
    root = Path(drive)
    if not root.exists():
        continue
    for child in sorted(root.iterdir()):
        name = child.name.lower()
        if any(k in name for k in ['godot', 'unirig', 'ai_env', 'ai_model', 'tools', 'game_center']):
            print('FOUND_DIR', child)
            if child.is_dir():
                try:
                    for sub in sorted(child.iterdir()):
                        sname = sub.name.lower()
                        if any(k in sname for k in ['godot', 'unirig']):
                            print('  SUB    ', sub)
                except PermissionError:
                    pass
"@
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
where godot: None
MISS   E:\ai_envs\unirig_py311\Scripts\python.exe
MISS   E:\ai_models\UniRig
MISS   E:\tools\Godot_v4.7.2\Godot_v4.7.2-stable_win64.exe
FOUND_DIR C:\tools
FOUND_DIR D:\ai_tools
FOUND_DIR D:\game_center
FOUND_DIR D:\Godot_v4.7.2-stable_win64
  SUB     D:\Godot_v4.7.2-stable_win64\Godot_v4.7.2-stable_win64.exe
  SUB     D:\Godot_v4.7.2-stable_win64\Godot_v4.7.2-stable_win64_console.exe
```

#### 後續補齊 UniRig 實機環境所需項目（`REAL_UNIRIG_E2E: BLOCKED`）
1. 建立獨立 Python 3.11 CUDA 虛擬環境（例如 `E:/ai_envs/unirig_py311/Scripts/python.exe`）並安裝 PyTorch CUDA 與 UniRig 依賴。
2. Clone UniRig 官方倉儲至 `E:/ai_models/UniRig` 並下載對應 Skeleton / Skin 推論權重。
3. 複製 `configs/runtime_env.example.yaml` 為 `configs/runtime_env.yaml`，填入實際 `unirig_python_exe`、`unirig_repo_root` 與 `godot_exe`（`D:/Godot_v4.7.2-stable_win64/Godot_v4.7.2-stable_win64.exe`）後，重跑 `pytest -v -s tests/test_stage3_real_unirig.py` 即可完成 Stage 3a 實機驗收。

---

### 驗證 2：執行全量單元測試（不含耗時實機標記）

**實際執行指令**：
```powershell
pytest -v -m "not real_blender and not real_unirig"
```

**退出碼**：`0`

**stdout/stderr 原文摘要（74 passed, 3 deselected in 3.37s）**：
```text
============================= test session starts =============================
platform win32 -- Python 3.11.9, pytest-9.2.0, pluggy-1.7.0 -- C:\Users\it\AppData\Local\Programs\Python\Python311\python.exe
cachedir: .pytest_cache
rootdir: D:\wangp-3d-plus
configfile: pyproject.toml
testpaths: tests
plugins: anyio-4.14.2, langsmith-0.10.15
collecting ... collected 77 items / 3 deselected / 74 selected
...
tests/test_stage3_unirig_adapter.py::TestUniRigAdapter::test_missing_unirig_env_fails_fast_without_spawning_subprocess PASSED [ 70%]
tests/test_stage3_unirig_adapter.py::TestUniRigAdapter::test_job_json_written_and_valid_fbx_succeeds PASSED [ 71%]
tests/test_stage3_unirig_adapter.py::TestUniRigAdapter::test_error_code_mapping[run_result0-None-RuntimeError: CUDA out of memory. Tried to allocate 2.00 GiB-E3001_UNIRIG_CUDA_OOM] PASSED [ 72%]
tests/test_stage3_unirig_adapter.py::TestUniRigAdapter::test_error_code_mapping[run_result1--finished with empty file-E3002_EMPTY_SKELETON] PASSED [ 74%]
tests/test_stage3_unirig_adapter.py::TestUniRigAdapter::test_error_code_mapping[run_result2-None-inference crashed-E3002_EMPTY_SKELETON] PASSED [ 75%]
tests/test_stage3_unirig_adapter.py::TestUniRigAdapter::test_error_code_mapping[run_result3-None--E9001_STAGE_TIMEOUT] PASSED [ 77%]
tests/test_stage3_unirig_adapter.py::TestUniRigAdapter::test_error_code_mapping[run_result4-None--E9002_USER_CANCELLED] PASSED [ 78%]
tests/test_stage3_unirig_adapter.py::TestUniRigAdapter::test_seed_change_resumes_stage3_without_rerunning_stage1_or_stage2 PASSED [ 79%]
...
================= 74 passed, 3 deselected, 1 warning in 3.37s =================
```

---

### 驗證 3：執行真實 Blender 4.2.1 LTS Stage 3b 實機 E2E 測試

**實際執行指令**：
```powershell
pytest -v -s tests/test_stage3_real_blender_rig.py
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

tests/test_stage3_real_blender_rig.py::test_real_blender_stage3b_normalize_manual_verify_and_empty_skeleton 
[Stage3b Normalize] rig_report.json:
{
  "engine_used": "unirig",
  "seed_used": 42,
  "bone_count": 3,
  "root_bone_names": [
    "Root"
  ],
  "has_cyclic_hierarchy": false,
  "has_negative_scale": false,
  "unskinned_vertex_ratio": 0.0,
  "textures_preserved": true,
  "is_manual_edited": false,
  "gate_passed": true,
  "warnings": []
}
[Stage3b Normalize] output_glb size = 5,568 bytes

[Stage3b Manual Verify] rig_report_manual.json:
{
  "engine_used": "manual_blender",
  "seed_used": 0,
  "bone_count": 3,
  "root_bone_names": [
    "Root"
  ],
  "has_cyclic_hierarchy": false,
  "has_negative_scale": false,
  "unskinned_vertex_ratio": 0.0,
  "textures_preserved": true,
  "is_manual_edited": true,
  "gate_passed": true,
  "warnings": []
}

[Stage3b Negative 0-Bone] rig_report_unrigged.json:
{
  "engine_used": "manual_blender",
  "seed_used": 0,
  "bone_count": 0,
  "root_bone_names": [],
  "has_cyclic_hierarchy": false,
  "has_negative_scale": false,
  "unskinned_vertex_ratio": 1.0,
  "textures_preserved": true,
  "is_manual_edited": true,
  "gate_passed": false,
  "warnings": [
    "no deform bones found in armature",
    "no root deform bone found",
    "unskinned_vertex_ratio (1.0000) exceeds 0.05"
  ]
}
PASSED

============================== warnings summary ===============================
C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages\anyio\pytest_plugin.py:14
  C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages\anyio\pytest_plugin.py:14: PytestRemovedIn10Warning: _pytest.python.CallSpec2 has been renamed to CallSpec.
  The CallSpec2 alias will be removed in pytest 10.
  Update imports to use CallSpec instead.
  See https://docs.pytest.org/en/stable/deprecations.html#callspec2-renamed
    from _pytest.python import CallSpec2

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
======================== 1 passed, 1 warning in 3.54s =========================
```

---

### 驗證 4：執行真實 UniRig E2E 測試

**實際執行指令**：
```powershell
pytest -v -s tests/test_stage3_real_unirig.py
```

**退出碼**：`0`（狀態：`SKIPPED` / **`REAL_UNIRIG_E2E: BLOCKED`**）

**stdout/stderr 原文**：
```text
============================= test session starts =============================
platform win32 -- Python 3.11.9, pytest-9.2.0, pluggy-1.7.0 -- C:\Users\it\AppData\Local\Programs\Python\Python311\python.exe
cachedir: .pytest_cache
rootdir: D:\wangp-3d-plus
configfile: pyproject.toml
plugins: anyio-4.14.2, langsmith-0.10.15
collecting ... collected 1 item

tests/test_stage3_real_unirig.py::test_real_unirig_and_stage3b_e2e SKIPPED

============================== warnings summary ===============================
C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages\anyio\pytest_plugin.py:14
  C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages\anyio\pytest_plugin.py:14: PytestRemovedIn10Warning: _pytest.python.CallSpec2 has been renamed to CallSpec.
  The CallSpec2 alias will be removed in pytest 10.
  Update imports to use CallSpec instead.
  See https://docs.pytest.org/en/stable/deprecations.html#callspec2-renamed
    from _pytest.python import CallSpec2

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
======================== 1 skipped, 1 warning in 0.04s ========================
```

---

### 驗證 5：全專案 AST 依賴邊界與單檔行數稽核及 Git 狀態

**實際執行指令**：
```powershell
python -c "..." ; git status --short ; git log -n 3 --oneline
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
OK     35 lines  engine_scripts/blender/manual_edit_helper.py
OK    306 lines  engine_scripts/blender/normalize_rig_for_godot.py
OK    253 lines  engine_scripts/blender/stage2_entry.py
OK     63 lines  engine_scripts/blender/verify_manual_rig.py
OK    154 lines  engine_scripts/unirig/unirig_worker.py
OK      1 lines  plugin_app/__init__.py
OK     28 lines  plugin_app/adapters/__init__.py
OK    340 lines  plugin_app/adapters/adapter_blender.py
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
OK Phase 4 dependency boundary & line-count audit passed.
 M plugin_app/adapters/__init__.py
 M plugin_app/adapters/adapter_blender.py
 M pyproject.toml
?? engine_scripts/blender/normalize_rig_for_godot.py
?? engine_scripts/blender/verify_manual_rig.py
?? engine_scripts/unirig/unirig_worker.py
?? plugin_app/adapters/adapter_unirig.py
?? tests/test_stage3_real_blender_rig.py
?? tests/test_stage3_real_unirig.py
?? tests/test_stage3_unirig_adapter.py
69171b8 feat(adapters): phase 3 wangp and blender stage 2 adapters with real optix e2e
fdccfe4 feat(job_orchestrator): phase 2 state machine, gpu mutex, subprocess runner, and orchestrator
d6b4266 feat(core_schemas): phase 1 schemas, atomic repository, and preset loader
```
