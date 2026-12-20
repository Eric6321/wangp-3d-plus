# Phase 2 驗證報告：模組 2 — `job_orchestrator`（排程、狀態機與資源隔離層）

- **執行日期**：2026-12-20
- **倉儲根目錄**：`D:/wangp-3d-plus`
- **前置提交（Phase 1）**：`d6b4266` — `feat(core_schemas): phase 1 schemas, atomic repository, and preset loader`（僅本機 commit，未 push）
- **Phase 2 狀態**：**`PASS`**（本階段變更尚未 commit，待人工確認後再推進 Phase 3）

---

## 1. 執行內容摘要

1. **獨立提交 Phase 1**：將 Phase 1 全部 9 個檔案建立本機 commit `d6b4266`。
2. **建立純抽象 Port 介面 `plugin_app/adapters/base.py`**：定義 `LogCallback`、`IModelSourceAdapter`、`IBlenderAdapter`、`IRiggerAdapter`、`IGodotAdapter`（零具體實作）。
3. **實作 `plugin_app/job_orchestrator/`（5 個檔案）**：
   - `gpu_mutex.py`：`GpuMutexManager`（多執行緒嚴格序列化、`vram_release_hook` 失敗即解鎖防死鎖、`cooldown_sec` 冷卻、`hold()` context manager 保證 `finally` 釋放）。
   - `subprocess_runner.py`：`SubprocessRunResult` 與 `SubprocessRunner`（Windows `CREATE_NEW_PROCESS_GROUP`、合併 stdout/stderr 背景執行緒即時串流至檔案與回呼、逾時與取消觸發 `taskkill /F /T /PID` 銷毀整棵進程樹）。
   - `state_machine.py`：`InvalidStateTransitionError`（`E9004_INVALID_STATE_TRANSITION`）、`PrerequisiteMissingError`（`E9003_PREREQUISITE_MISSING`）、`ALLOWED_TRANSITIONS` 白名單、`STABLE_MILESTONES`、`JobStateMachine`。
   - `orchestrator.py`：`PipelineOrchestrator`（支援 `create_job`、`run_from_stage`、靜態分流跳過 Stage 3、GPU 鎖精準邊界、斷點續跑、`cancel_active_job`、`open_manual_edit`、`sync_manual_edit` 與 `publish_asset`）。
   - `__init__.py`：統一匯出公開類別與例外（`__all__`）。
4. **撰寫完整測試套件**：`tests/conftest.py`、`test_state_machine.py`、`test_gpu_mutex.py`、`test_subprocess_runner.py`（**啟動真實本機 Python 子程序與孫子進程，禁止 Mock `Popen`**）、`test_orchestrator.py`（完整涵蓋 SD 流程 A/B/C、靜態道具分流與負向案例）。全量 `pytest -v` 共 **57 passed in 3.13s**。
5. **附帶唯讀探測 `E:/blender_plugin/lowpoly_remesher/scripts/blender/`**：盤點既有腳本、CLI 參數與 Python API 簽章，為 Phase 3 精準橋接鋪路。

---

## 2. 產出與修改檔案清單（含行數與大小）

| 狀態 | 檔案路徑 | 行數 | 大小 |
| --- | --- | ---: | ---: |
| Added | `plugin_app/adapters/base.py` | 136 | 4,020 bytes |
| Modified | `plugin_app/job_orchestrator/__init__.py` | 25 | 705 bytes |
| Added | `plugin_app/job_orchestrator/gpu_mutex.py` | 86 | 2,837 bytes |
| Added | `plugin_app/job_orchestrator/subprocess_runner.py` | 144 | 4,808 bytes |
| Added | `plugin_app/job_orchestrator/state_machine.py` | 152 | 5,113 bytes |
| Added | `plugin_app/job_orchestrator/orchestrator.py` | 501 | 19,027 bytes |
| Modified | `tests/conftest.py` | 368 | 13,171 bytes |
| Added | `tests/test_state_machine.py` | 133 | 5,052 bytes |
| Added | `tests/test_gpu_mutex.py` | 83 | 3,245 bytes |
| Added | `tests/test_subprocess_runner.py` | 128 | 4,396 bytes |
| Added | `tests/test_orchestrator.py` | 225 | 8,985 bytes |
| Added | `docs/reports/PHASE_2_REPORT.md` | — | 本報告 |

---

## 3. 強制實機驗證紀錄（未刪改原文輸出）

### 驗證 1：執行全量 pytest（Phase 1 + Phase 2，含真實子程序進程樹終止測試）

**實際執行指令**：
```powershell
pytest -v
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
============================= test session starts =============================
platform win32 -- Python 3.11.9, pytest-9.2.0, pluggy-1.7.0 -- C:\Users\it\AppData\Local\Programs\Python\Python311\python.exe
cachedir: .pytest_cache
rootdir: D:\wangp-3d-plus
configfile: pyproject.toml
testpaths: tests
plugins: anyio-4.14.2, langsmith-0.10.15
collecting ... collected 57 items

tests/test_core_schemas.py::TestYamlPresetLoading::test_load_real_runtime_env_example PASSED [  1%]
tests/test_core_schemas.py::TestYamlPresetLoading::test_load_real_presets_all_five_categories PASSED [  3%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_extra_fields_forbidden[<lambda>0] PASSED [  5%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_extra_fields_forbidden[<lambda>1] PASSED [  7%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_extra_fields_forbidden[<lambda>2] PASSED [  8%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_extra_fields_forbidden[<lambda>3] PASSED [ 10%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_extra_fields_forbidden[<lambda>4] PASSED [ 12%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_extra_fields_forbidden[<lambda>5] PASSED [ 14%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_extra_fields_forbidden[<lambda>6] PASSED [ 15%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_extra_fields_forbidden[<lambda>7] PASSED [ 17%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_extra_fields_forbidden[<lambda>8] PASSED [ 19%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_runtime_env_config_is_frozen PASSED [ 21%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_stage1_external_import_requires_source_path PASSED [ 22%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_stage4b_invalid_distances_rejected[bad_distances0] PASSED [ 24%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_stage4b_invalid_distances_rejected[bad_distances1] PASSED [ 26%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_stage4b_invalid_distances_rejected[bad_distances2] PASSED [ 28%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_stage4b_invalid_distances_rejected[bad_distances3] PASSED [ 29%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_stage4b_invalid_distances_rejected[bad_distances4] PASSED [ 31%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_stage4b_invalid_distances_rejected[bad_distances5] PASSED [ 33%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_stage4b_distances_sorted_automatically PASSED [ 35%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_failed_gate_reports_allow_zero_counts PASSED [ 36%]
tests/test_core_schemas.py::TestAssetManifestRouting::test_active_delivery_glb_branching PASSED [ 38%]
tests/test_core_schemas.py::TestManifestRepository::test_sanitize_slug[Vampire Knight!! #01-vampire_knight_01] PASSED [ 40%]
tests/test_core_schemas.py::TestManifestRepository::test_sanitize_slug[  ---Iron__Sword---  -iron_sword] PASSED [ 42%]
tests/test_core_schemas.py::TestManifestRepository::test_sanitize_slug[\u5438\u8840\u9b3c\u9a0e\u58eb-asset] PASSED [ 43%]
tests/test_core_schemas.py::TestManifestRepository::test_sanitize_slug[!!!@@@###-asset] PASSED [ 45%]
tests/test_core_schemas.py::TestManifestRepository::test_sanitize_slug[\u89d2\u8272 Hero-02 \u6e2c\u8a66-hero_02] PASSED [ 47%]
tests/test_core_schemas.py::TestManifestRepository::test_generate_asset_id_format PASSED [ 49%]
tests/test_core_schemas.py::TestManifestRepository::test_create_workspace_and_save_atomic_roundtrip PASSED [ 50%]
tests/test_core_schemas.py::TestManifestRepository::test_load_missing_raises_file_not_found PASSED [ 52%]
tests/test_core_schemas.py::TestManifestRepository::test_list_summaries_sorted_desc_and_corrupted_resilience PASSED [ 54%]
tests/test_core_schemas.py::TestPresetLoaderRuntimeChecks::test_check_runtime_paths_and_require_paths_for_stage PASSED [ 56%]
tests/test_gpu_mutex.py::TestGpuMutexManager::test_multithreaded_strict_serialization_zero_overlap PASSED [ 57%]
tests/test_gpu_mutex.py::TestGpuMutexManager::test_vram_release_hook_called_and_failure_does_not_deadlock PASSED [ 59%]
tests/test_gpu_mutex.py::TestGpuMutexManager::test_exception_inside_hold_still_releases_and_runs_cooldown PASSED [ 61%]
tests/test_orchestrator.py::TestOrchestratorFlows::test_flow_a_rigged_character_full_pipeline_to_published PASSED [ 63%]
tests/test_orchestrator.py::TestOrchestratorFlows::test_static_prop_skips_stage3_and_external_import_skips_gpu_lock PASSED [ 64%]
tests/test_orchestrator.py::TestOrchestratorFlows::test_flow_b_stage3_failure_preserves_optimized_and_resumes_with_new_seed PASSED [ 66%]
tests/test_orchestrator.py::TestOrchestratorFlows::test_flow_c_manual_blender_edit_and_sync_then_stage4b PASSED [ 68%]
tests/test_orchestrator.py::TestOrchestratorNegativeCases::test_stage2_gate1_fail_blocks_stage3 PASSED [ 70%]
tests/test_orchestrator.py::TestOrchestratorNegativeCases::test_cancel_active_job_records_e9002_and_releases_gpu_lock PASSED [ 71%]
tests/test_orchestrator.py::TestOrchestratorNegativeCases::test_publish_before_verified_is_rejected PASSED [ 73%]
tests/test_state_machine.py::TestJobStateMachineTransitions::test_full_happy_path_updates_last_valid_status PASSED [ 75%]
tests/test_state_machine.py::TestJobStateMachineTransitions::test_failed_preserves_last_valid_status_and_allows_resume PASSED [ 77%]
tests/test_state_machine.py::TestJobStateMachineTransitions::test_illegal_transitions_raise_error[CREATED-OPTIMIZING] PASSED [ 78%]
tests/test_state_machine.py::TestJobStateMachineTransitions::test_illegal_transitions_raise_error[CREATED-VERIFIED] PASSED [ 80%]
tests/test_state_machine.py::TestJobStateMachineTransitions::test_illegal_transitions_raise_error[CREATED-PUBLISHED] PASSED [ 82%]
tests/test_state_machine.py::TestJobStateMachineTransitions::test_illegal_transitions_raise_error[GENERATED-RIGGING] PASSED [ 84%]
tests/test_state_machine.py::TestJobStateMachineTransitions::test_illegal_transitions_raise_error[OPTIMIZED-PUBLISHED] PASSED [ 85%]
tests/test_state_machine.py::TestJobStateMachineTransitions::test_illegal_transitions_raise_error[RIGGED-PUBLISHED] PASSED [ 87%]
tests/test_state_machine.py::TestJobStateMachineTransitions::test_illegal_transitions_raise_error[MANUAL_EDITING-VERIFIED] PASSED [ 89%]
tests/test_state_machine.py::TestJobStateMachineTransitions::test_illegal_transitions_raise_error[GENERATING-OPTIMIZED] PASSED [ 91%]
tests/test_state_machine.py::TestStagePrerequisites::test_missing_prerequisites_raise_error PASSED [ 92%]
tests/test_state_machine.py::TestStagePrerequisites::test_existing_prerequisites_pass PASSED [ 94%]
tests/test_subprocess_runner.py::TestSubprocessRunnerRealProcesses::test_completed_streams_stdout_and_stderr_to_file_and_callback PASSED [ 96%]
tests/test_subprocess_runner.py::TestSubprocessRunnerRealProcesses::test_timeout_kills_parent_and_grandchild_process_tree PASSED [ 98%]
tests/test_subprocess_runner.py::TestSubprocessRunnerRealProcesses::test_cancel_event_terminates_running_process_tree PASSED [100%]

============================== warnings summary ===============================
C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages\anyio\pytest_plugin.py:14
  C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages\anyio\pytest_plugin.py:14: PytestRemovedIn10Warning: _pytest.python.CallSpec2 has been renamed to CallSpec.
  The CallSpec2 alias will be removed in pytest 10.
  Update imports to use CallSpec instead.
  See https://docs.pytest.org/en/stable/deprecations.html#callspec2-renamed
    from _pytest.python import CallSpec2

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
======================== 57 passed, 1 warning in 3.13s ========================
```

---

### 驗證 2：全專案 AST 依賴邊界與單檔行數稽核（500 警戒 / 650 硬上限）

**實際執行指令**：
```powershell
python -c @"
import ast
from pathlib import Path

rules = {
    'core_schemas': {'schemas', 'bpy', 'torch', 'gradio', 'job_orchestrator', 'adapters', 'controller', 'frontend'},
    'adapters': {'schemas', 'bpy', 'torch', 'gradio', 'job_orchestrator', 'controller', 'frontend'},
    'job_orchestrator': {'schemas', 'bpy', 'torch', 'gradio', 'controller', 'frontend'},
}
forbidden_names = {'utils.py', 'helpers.py', 'common.py'}

py_files = sorted(Path('plugin_app').rglob('*.py'))
assert py_files, 'No python files under plugin_app'

for p in py_files:
    assert p.name not in forbidden_names, f'Forbidden filename: {p}'
    text = p.read_text(encoding='utf-8')
    lines = len(text.splitlines())
    assert lines <= 650, f'Hard line limit (>650) exceeded: {p} ({lines} lines)'
    layer = p.parts[1] if len(p.parts) > 2 else ''
    forbidden = rules.get(layer, set())
    tree = ast.parse(text, filename=str(p))
    for node in ast.walk(tree):
        mods = []
        if isinstance(node, ast.Import):
            mods = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods = [node.module]
        for m in mods:
            hit = set(m.split('.')) & forbidden
            assert not hit, f'Forbidden import {m} in {p}'
    tag = 'WARN' if lines > 500 else 'OK  '
    print(f'{tag} {lines:4d} lines  {p.as_posix()}')
print('OK Phase 2 dependency boundary & line-count audit passed.')
"@
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
OK      1 lines  plugin_app/__init__.py
OK      1 lines  plugin_app/adapters/__init__.py
OK    136 lines  plugin_app/adapters/base.py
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
OK Phase 2 dependency boundary & line-count audit passed.
```

---

### 驗證 3：唯讀探測 `E:/blender_plugin/lowpoly_remesher/scripts/blender/`

**實際執行指令**：
```powershell
python -c @"
from pathlib import Path
root = Path('E:/blender_plugin/lowpoly_remesher/scripts/blender')
if not root.exists():
    print('MISS', root)
else:
    for p in sorted(root.rglob('*')):
        if p.is_file() and '__pycache__' not in p.parts:
            print(f'{p.stat().st_size:7d} bytes  {p.relative_to(root).as_posix()}')
"@
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
   5532 bytes  probe_env.py
  21249 bytes  retopo_bake_pipeline.py
   3645 bytes  verify_glb_metrics.py
```

#### Phase 3 橋接對接摘要（唯讀檢視結果）
1. **`E:/blender_plugin/lowpoly_remesher/scripts/blender/retopo_bake_pipeline.py`**（569 行）：
   - **可直接匯入的 Python API**：
     `run_retopo_and_bake(input_glb=None, output_glb=None, engine="requad", target_faces=2500, tex_size=1024, extrusion=0.0, preview_path=None, source_obj=None) -> dict`
     - 內部依序執行 `configure_cycles_gpu(samples=16)` → `reset_scene_clean()` → `step_a_import_and_normalize(input_glb)` → `step_b_retopology(asset_high, engine, target_faces)` → `step_c_smart_uv(asset_low)` → `step_d_bake_textures(asset_high, asset_low, tex_size, calc_extrusion)` → `set_origin_to_bottom_center(asset_low, ground_to_world_origin=True)` → `step_e_cleanup_and_export(...)`。
     - 回傳字典包含：`status`, `input_file`, `output_file`, `engine`, `input_tris`, `output_quads`, `output_tris`, `input_size_kb`, `output_size_kb`, `size_reduction_pct`, `duration_sec`, `low_object_name`, `origin_bottom_center`。
     - **Phase 3 關鍵注意**：在 `run_retopo_and_bake()` 完成後（匯出 `baked.glb` 後且 `reset_scene_clean()` 之前），場景仍保留 `asset_low` 與完整材質節點，因此 `engine_scripts/blender/stage2_entry.py` 可直接於匯入 `retopo_bake_pipeline` 執行完畢後另存 `02_baked/{slug}_work.blend`，且須注意將 `E:/blender_plugin/lowpoly_remesher/scripts/blender`（而非僅根目錄）插入 `sys.path`。
   - **CLI 參數**：`--input`, `--output`, `--batch-dir`, `--out-dir`, `--skip-existing`, `--preset {hero,unit,prop}`, `--engine {requad,autoremesher,quadriflow}`, `--target-faces`, `--tex-size`, `--extrusion`, `--preview`, `--report-json`。
2. **`E:/blender_plugin/lowpoly_remesher/scripts/blender/verify_glb_metrics.py`**（102 行）：
   - **CLI 參數**：`--input`（必填，匯出之 `.glb`）、`--expected-tex-size`（預設 `1024`）。
   - **檢查邏輯**：清空場景後重新匯入 `.glb`，輸出 `MESH_METRICS`、`ORIGIN_METRICS`、`EMBEDDED_IMAGES_COUNT`、逐張貼圖的 `min`/`max`/`var`/`non_black` 與 `VERIFY_STATUS: PASS|FAIL`（不通過時 `sys.exit(1)`）。

---

### 驗證 4：Git 狀態與歷史確認

**實際執行指令**：
```powershell
git status --short; git log -n 3 --oneline
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
 M plugin_app/job_orchestrator/__init__.py
 M tests/conftest.py
?? plugin_app/adapters/base.py
?? plugin_app/job_orchestrator/gpu_mutex.py
?? plugin_app/job_orchestrator/orchestrator.py
?? plugin_app/job_orchestrator/state_machine.py
?? plugin_app/job_orchestrator/subprocess_runner.py
?? tests/test_gpu_mutex.py
?? tests/test_orchestrator.py
?? tests/test_state_machine.py
?? tests/test_subprocess_runner.py
d6b4266 feat(core_schemas): phase 1 schemas, atomic repository, and preset loader
d134c02 chore: phase 0 project scaffold, pyproject, and godot import templates
f657b7a chore: pre-flight fix for gitignore, schema contracts, and agent discipline
```
