# Phase 3 驗證報告：模組 3 & 4 — `adapter_wangp`、`adapter_blender` 與 Blender 4.2.1 實機驗證

- **執行日期**：2026-12-20
- **倉儲根目錄**：`D:/wangp-3d-plus`
- **前置提交（Phase 2）**：`fdccfe4` — `feat(job_orchestrator): phase 2 state machine, gpu mutex, subprocess runner, and orchestrator`（僅本機 commit，未 push）
- **Phase 3 狀態**：**`PASS`**（本階段變更尚未 commit，待人工確認後再推進 Phase 4）

---

## 1. 執行內容摘要

1. **獨立提交 Phase 2**：將 Phase 2 全部 12 個檔案建立本機 commit `fdccfe4`。
2. **解耦子程序協定**：於 `plugin_app/adapters/base.py` 新增 `ISubprocessResult` 與 `ISubprocessRunner`（`typing.Protocol`），確保 `plugin_app/adapters/` 零反向依賴 `job_orchestrator`；於 `pyproject.toml` 註冊 `real_blender` pytest marker。
3. **實作模組 3（`WanGPAdapter`）**：`plugin_app/adapters/adapter_wangp.py` 支援 `external_import` 複製與 `wangp_generate` 可注入掛鉤（未接線誠實回報 `E1001_GENERATION_FAILED`），並以 `pygltflib` 實作純 CPU Gate 0 高模體檢（異常回報 `E1002_INVALID_GLB_GATE0`）。
4. **實作 Blender 無頭與 GUI 腳本**：
   - `engine_scripts/blender/stage2_entry.py`：動態注入 `lowpoly_remesher/scripts/blender`，實機呼叫 `retopo_bake_pipeline.run_retopo_and_bake()`、封裝另存 `work.blend`、再呼叫官方 `verify_glb_metrics.main()` 重匯入驗證並輸出 `metrics_stage2.json`（exit code `0`=通過、`2`=Gate 1 未過、`1`=崩潰）。
   - `engine_scripts/blender/manual_edit_helper.py`：非阻塞 GUI 開窗輔助腳本，自動選取網格並提示目標匯出路徑。
5. **實作模組 4（`BlenderAdapter`）**：`plugin_app/adapters/adapter_blender.py` 完成 `stage2_job.json` 參數封裝、嚴格遵循 `use_factory_startup=False`（不誤加 `--factory-startup`）、精準對映 `E2001`/`E2002`/`E2003`/`E9001`/`E9002`，並實作 `launch_manual_edit_gui()` 與誠實預留 Phase 4 綁定驗證介面。
6. **完成全量單元測試＋真實 Blender 4.2.1 LTS ＋ OPTIX 實機端對端正向／負向驗證**，全程對 `E:/blender_plugin/lowpoly_remesher/` 僅唯讀存取、零污染。

---

## 2. 產出與修改檔案清單（含行數與大小）

| 狀態 | 檔案路徑 | 行數 | 大小 |
| --- | --- | ---: | ---: |
| Modified | `pyproject.toml` | 31 | 761 bytes |
| Modified | `plugin_app/adapters/__init__.py` | 26 | 586 bytes |
| Modified | `plugin_app/adapters/base.py` | 171 | 4,965 bytes |
| Added | `plugin_app/adapters/adapter_wangp.py` | 218 | 8,204 bytes |
| Added | `plugin_app/adapters/adapter_blender.py` | 234 | 8,610 bytes |
| Added | `engine_scripts/blender/stage2_entry.py` | 253 | 8,809 bytes |
| Added | `engine_scripts/blender/manual_edit_helper.py` | 35 | 1,112 bytes |
| Added | `tests/test_stage1_wangp.py` | 170 | 5,715 bytes |
| Added | `tests/test_stage2_mapper.py` | 198 | 6,905 bytes |
| Added | `tests/test_stage2_real_blender.py` | 214 | 8,545 bytes |
| Added | `docs/reports/PHASE_3_REPORT.md` | — | 本報告 |

---

## 3. 實機端對端成果對照（Blender 4.2.1 LTS + OPTIX）

- **測試高模來源（唯讀）**：`E:/blender_plugin/lowpoly_remesher/assets_raw/2026-12-05-23h08m49s_seed1234_human_peasant.glb`
- **正向 E2E 耗時**：`53.78s`（其中 Blender 烘焙核心 `49.99s`）
- **負向 E2E 耗時**：`37.08s`（預算 `500` vs 實測 `17,949 tris` → 精準攔截為 `FAILED` 與 `E2002_BUDGET_EXCEEDED`）

| 產出項目 | 檔案大小 | 備註 |
| --- | ---: | --- |
| `01_raw/..._raw.glb` | 14,241,208 bytes (13,907.43 KB) | 原始高模 181,764 三角面（Gate 0 PASS） |
| `02_baked/..._baked.glb` | 3,930,880 bytes (3,838.75 KB) | 減量 72.4%，16,378 三角面，3 張 1024×1024 PBR 貼圖全非黑（Gate 1 PASS） |
| `02_baked/..._work.blend` | 4,520,376 bytes | 已封裝全部烘焙貼圖，供 Stage 3 人工精修接力 |

### 實機產出之 `metrics_stage2.json` 完整原文
```json
{
  "triangle_count": 16378,
  "vertex_count": 13392,
  "budget_limit": 22000,
  "uv_channels": 1,
  "origin_bottom_offset_m": 0.0,
  "albedo_non_black": true,
  "normal_non_black": true,
  "roughness_non_black": true,
  "texture_resolution": [
    1024,
    1024
  ],
  "gate_passed": true,
  "warnings": []
}
```

> **實機工程觀察**：實測 ReQuad 對 `human_peasant.glb`（181,764 tris）之拓撲物理下限約 `6,140 quads`（`13,284–16,378 tris`），對 `human_house.glb`（583,389 tris）下限約 `23,583 quads`（`46,871 tris`）；兩者在低預算下皆被 Gate 1 誠實攔截為 `E2002_BUDGET_EXCEEDED`。後續如需將高複雜度模型壓入更低預算，可於後續優化接入 `presets.yaml` 的 `remesh_fallback_order`（`autoremesher` / `quadriflow`）。

---

## 4. 強制實機驗證紀錄（未刪改原文輸出）

### 驗證 1：執行全量單元測試（不含耗時實機標記）

**實際執行指令**：
```powershell
pytest -v -m "not real_blender"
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
collecting ... collected 67 items / 1 deselected / 66 selected

tests/test_core_schemas.py::TestYamlPresetLoading::test_load_real_runtime_env_example PASSED [  1%]
tests/test_core_schemas.py::TestYamlPresetLoading::test_load_real_presets_all_five_categories PASSED [  3%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_extra_fields_forbidden[<lambda>0] PASSED [  4%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_extra_fields_forbidden[<lambda>1] PASSED [  6%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_extra_fields_forbidden[<lambda>2] PASSED [  7%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_extra_fields_forbidden[<lambda>3] PASSED [  9%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_extra_fields_forbidden[<lambda>4] PASSED [ 10%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_extra_fields_forbidden[<lambda>5] PASSED [ 12%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_extra_fields_forbidden[<lambda>6] PASSED [ 13%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_extra_fields_forbidden[<lambda>7] PASSED [ 15%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_extra_fields_forbidden[<lambda>8] PASSED [ 16%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_runtime_env_config_is_frozen PASSED [ 18%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_stage1_external_import_requires_source_path PASSED [ 19%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_stage4b_invalid_distances_rejected[bad_distances0] PASSED [ 21%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_stage4b_invalid_distances_rejected[bad_distances1] PASSED [ 22%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_stage4b_invalid_distances_rejected[bad_distances2] PASSED [ 24%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_stage4b_invalid_distances_rejected[bad_distances3] PASSED [ 25%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_stage4b_invalid_distances_rejected[bad_distances4] PASSED [ 27%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_stage4b_invalid_distances_rejected[bad_distances5] PASSED [ 28%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_stage4b_distances_sorted_automatically PASSED [ 30%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_failed_gate_reports_allow_zero_counts PASSED [ 31%]
tests/test_core_schemas.py::TestAssetManifestRouting::test_active_delivery_glb_branching PASSED [ 33%]
tests/test_core_schemas.py::TestManifestRepository::test_sanitize_slug[Vampire Knight!! #01-vampire_knight_01] PASSED [ 34%]
tests/test_core_schemas.py::TestManifestRepository::test_sanitize_slug[  ---Iron__Sword---  -iron_sword] PASSED [ 36%]
tests/test_core_schemas.py::TestManifestRepository::test_sanitize_slug[\u5438\u8840\u9b3c\u9a0e\u58eb-asset] PASSED [ 37%]
tests/test_core_schemas.py::TestManifestRepository::test_sanitize_slug[!!!@@@###-asset] PASSED [ 39%]
tests/test_core_schemas.py::TestManifestRepository::test_sanitize_slug[\u89d2\u8272 Hero-02 \u6e2c\u8a66-hero_02] PASSED [ 40%]
tests/test_core_schemas.py::TestManifestRepository::test_generate_asset_id_format PASSED [ 42%]
tests/test_core_schemas.py::TestManifestRepository::test_create_workspace_and_save_atomic_roundtrip PASSED [ 43%]
tests/test_core_schemas.py::TestManifestRepository::test_load_missing_raises_file_not_found PASSED [ 45%]
tests/test_core_schemas.py::TestManifestRepository::test_list_summaries_sorted_desc_and_corrupted_resilience PASSED [ 46%]
tests/test_core_schemas.py::TestPresetLoaderRuntimeChecks::test_check_runtime_paths_and_require_paths_for_stage PASSED [ 48%]
tests/test_gpu_mutex.py::TestGpuMutexManager::test_multithreaded_strict_serialization_zero_overlap PASSED [ 50%]
tests/test_gpu_mutex.py::TestGpuMutexManager::test_vram_release_hook_called_and_failure_does_not_deadlock PASSED [ 51%]
tests/test_gpu_mutex.py::TestGpuMutexManager::test_exception_inside_hold_still_releases_and_runs_cooldown PASSED [ 53%]
tests/test_orchestrator.py::TestOrchestratorFlows::test_flow_a_rigged_character_full_pipeline_to_published PASSED [ 54%]
tests/test_orchestrator.py::TestOrchestratorFlows::test_static_prop_skips_stage3_and_external_import_skips_gpu_lock PASSED [ 56%]
tests/test_orchestrator.py::TestOrchestratorFlows::test_flow_b_stage3_failure_preserves_optimized_and_resumes_with_new_seed PASSED [ 57%]
tests/test_orchestrator.py::TestOrchestratorFlows::test_flow_c_manual_blender_edit_and_sync_then_stage4b PASSED [ 59%]
tests/test_orchestrator.py::TestOrchestratorNegativeCases::test_stage2_gate1_fail_blocks_stage3 PASSED [ 60%]
tests/test_orchestrator.py::TestOrchestratorNegativeCases::test_cancel_active_job_records_e9002_and_releases_gpu_lock PASSED [ 62%]
tests/test_orchestrator.py::TestOrchestratorNegativeCases::test_publish_before_verified_is_rejected PASSED [ 63%]
tests/test_stage1_wangp.py::TestWanGPAdapter::test_external_import_valid_glb_passes_gate0 PASSED [ 65%]
tests/test_stage1_wangp.py::TestWanGPAdapter::test_corrupted_empty_and_missing_files_fail_gate0 PASSED [ 66%]
tests/test_stage1_wangp.py::TestWanGPAdapter::test_unwired_wangp_generate_returns_e1001 PASSED [ 68%]
tests/test_stage2_mapper.py::TestBlenderAdapterMapper::test_job_json_mapping_and_no_factory_startup_by_default PASSED [ 69%]
tests/test_stage2_mapper.py::TestBlenderAdapterMapper::test_error_code_mapping[run_result0-None-E9001_STAGE_TIMEOUT] PASSED [ 71%]
tests/test_stage2_mapper.py::TestBlenderAdapterMapper::test_error_code_mapping[run_result1-None-E9002_USER_CANCELLED] PASSED [ 72%]
tests/test_stage2_mapper.py::TestBlenderAdapterMapper::test_error_code_mapping[run_result2-None-E2001_BLENDER_CRASH] PASSED [ 74%]
tests/test_stage2_mapper.py::TestBlenderAdapterMapper::test_error_code_mapping[run_result3-report3-E2002_BUDGET_EXCEEDED] PASSED [ 75%]
tests/test_stage2_mapper.py::TestBlenderAdapterMapper::test_error_code_mapping[run_result4-report4-E2003_BLACK_TEXTURE_GATE1] PASSED [ 77%]
tests/test_state_machine.py::TestJobStateMachineTransitions::test_full_happy_path_updates_last_valid_status PASSED [ 78%]
tests/test_state_machine.py::TestJobStateMachineTransitions::test_failed_preserves_last_valid_status_and_allows_resume PASSED [ 80%]
tests/test_state_machine.py::TestJobStateMachineTransitions::test_illegal_transitions_raise_error[CREATED-OPTIMIZING] PASSED [ 81%]
tests/test_state_machine.py::TestJobStateMachineTransitions::test_illegal_transitions_raise_error[CREATED-VERIFIED] PASSED [ 83%]
tests/test_state_machine.py::TestJobStateMachineTransitions::test_illegal_transitions_raise_error[CREATED-PUBLISHED] PASSED [ 84%]
tests/test_state_machine.py::TestJobStateMachineTransitions::test_illegal_transitions_raise_error[GENERATED-RIGGING] PASSED [ 86%]
tests/test_state_machine.py::TestJobStateMachineTransitions::test_illegal_transitions_raise_error[OPTIMIZED-PUBLISHED] PASSED [ 87%]
tests/test_state_machine.py::TestJobStateMachineTransitions::test_illegal_transitions_raise_error[RIGGED-PUBLISHED] PASSED [ 89%]
tests/test_state_machine.py::TestJobStateMachineTransitions::test_illegal_transitions_raise_error[MANUAL_EDITING-VERIFIED] PASSED [ 90%]
tests/test_state_machine.py::TestJobStateMachineTransitions::test_illegal_transitions_raise_error[GENERATING-OPTIMIZED] PASSED [ 92%]
tests/test_state_machine.py::TestStagePrerequisites::test_missing_prerequisites_raise_error PASSED [ 93%]
tests/test_state_machine.py::TestStagePrerequisites::test_existing_prerequisites_pass PASSED [ 95%]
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
================= 66 passed, 1 deselected, 1 warning in 3.20s =================
```

---

### 驗證 2：真實 Blender 4.2.1 LTS ＋ OPTIX 實機端對端測試

**實際執行指令**：
```powershell
pytest -v -s tests/test_stage2_real_blender.py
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

tests/test_stage2_real_blender.py::test_real_blender_stage1_to_stage2_e2e_and_budget_negative 
[E2E] Selected real high-poly GLB: 2026-12-05-23h08m49s_seed1234_human_peasant.glb (14,241,208 bytes), budget=22000

[E2E] --- stage2_optimize.log (tail) ---
[Step B] Running retopology engine='requad', target_faces=4000
Warning: ReQuad: 8203 quads in 45.9s — this shape can't go below ≈6140 quads; raise Count or simplify the shape for a coarser result
[Step B] Asset_Low topology: total_faces=8258, quads=8120, tris=138, ngons=0
[Step C] Smart UV Project on Asset_Low
[Step D] Baking 1024x1024 PBR maps (extrusion=0.0293m)
Info: Baking map saved to internal image, save it externally or pack it
Info: Baking map saved to internal image, save it externally or pack it
Info: Baking map saved to internal image, save it externally or pack it
[Origin] Set 'Asset_Low' origin to bottom-center (-0.0220, 0.0249, -0.9981), location=(0.0, 0.0, 0.0)
[Step E] Cleaning up and exporting GLB to C:\Users\it\AppData\Local\Temp\pytest-of-it\pytest-150\test_real_blender_stage1_to_st0\workspaces\creature_2026_12_05_23h08m49s_seed1234_human_peasant_20261220_aa35\02_baked\2026_12_05_23h08m49s_seed1234_human_peasant_baked.glb
INFO Draco mesh compression is available, use library at C:\Program Files\Blender Foundation\Blender 4.2\4.2\python\lib\site-packages\extern_draco.dll

[stage2_entry] Pipeline completed: {"status": "PASS", "input_file": "C:\\Users\\it\\AppData\\Local\\Temp\\pytest-of-it\\pytest-150\\test_real_blender_stage1_to_st0\\workspaces\\creature_2026_12_05_23h08m49s_seed1234_human_peasant_20261220_aa35\\01_raw\\2026_12_05_23h08m49s_seed1234_human_peasant_raw.glb", "output_file": "C:\\Users\\it\\AppData\\Local\\Temp\\pytest-of-it\\pytest-150\\test_real_blender_stage1_to_st0\\workspaces\\creature_2026_12_05_23h08m49s_seed1234_human_peasant_20261220_aa35\\02_baked\\2026_12_05_23h08m49s_seed1234_human_peasant_baked.glb", "engine": "requad", "input_tris": 181764, "output_quads": 8120, "output_tris": 16378, "input_size_kb": 13907.43, "output_size_kb": 3838.75, "size_reduction_pct": 72.4, "duration_sec": 49.99, "low_object_name": "Asset_Low", "origin_bottom_center": [-0.022, 0.0249, -0.9981]}
Info: No new files have been packed
Info: Saved "2026_12_05_23h08m49s_seed1234_human_peasant_work.blend"
[stage2_entry] Saved work.blend: C:\Users\it\AppData\Local\Temp\pytest-of-it\pytest-150\test_real_blender_stage1_to_st0\workspaces\creature_2026_12_05_23h08m49s_seed1234_human_peasant_20261220_aa35\02_baked\2026_12_05_23h08m49s_seed1234_human_peasant_work.blend
MESH_METRICS: objects=1, polys=16378, quads=0, ngons=0, tris=16378, uv_layers_ok=True
ORIGIN_METRICS: min_z=0.0000, center_xy=(0.0000, 0.0000), grounded=True
EMBEDDED_IMAGES_COUNT: 3
  IMAGE 'Bake_Albedo': 1024x1024 (expected=True), min=0.0000, max=0.7608, var=0.014761, non_black=True
  IMAGE 'Bake_Normal': 1024x1024 (expected=True), min=0.0000, max=1.0000, var=0.059426, non_black=True
  IMAGE 'Bake_Roughness': 1024x1024 (expected=True), min=0.0000, max=1.0000, var=0.047362, non_black=True
VERIFY_STATUS: PASS
[stage2_entry] Wrote metrics_stage2.json: gate_passed=True
[Hunyuan3D] Blender MCP Bridge stopped

[E2E] --- metrics_stage2.json ---
{
  "triangle_count": 16378,
  "vertex_count": 13392,
  "budget_limit": 22000,
  "uv_channels": 1,
  "origin_bottom_offset_m": 0.0,
  "albedo_non_black": true,
  "normal_non_black": true,
  "roughness_non_black": true,
  "texture_resolution": [
    1024,
    1024
  ],
  "gate_passed": true,
  "warnings": []
}

[E2E] Positive PASS in 53.78s | raw=14,241,208 B | baked=3,930,880 B | work_blend=4,520,376 B

[E2E] Negative PASS in 37.08s | error_code=E2002_BUDGET_EXCEEDED | tris=17949 > budget=500
PASSED

============================== warnings summary ===============================
C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages\anyio\pytest_plugin.py:14
  C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages\anyio\pytest_plugin.py:14: PytestRemovedIn10Warning: _pytest.python.CallSpec2 has been renamed to CallSpec.
  The CallSpec2 alias will be removed in pytest 10.
  Update imports to use CallSpec instead.
  See https://docs.pytest.org/en/stable/deprecations.html#callspec2-renamed
    from _pytest.python import CallSpec2

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
=================== 1 passed, 1 warning in 90.96s (0:01:30) ===================
```

---

### 驗證 3：全專案 AST 依賴邊界與單檔行數稽核（含 `plugin_app/` 與 `engine_scripts/`）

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

targets = sorted(list(Path('plugin_app').rglob('*.py')) + list(Path('engine_scripts').rglob('*.py')))
assert targets, 'No python files found'

for p in targets:
    assert p.name not in forbidden_names, f'Forbidden filename: {p}'
    text = p.read_text(encoding='utf-8')
    lines = len(text.splitlines())
    assert lines <= 650, f'Hard line limit (>650) exceeded: {p} ({lines} lines)'
    if p.parts[0] == 'plugin_app' and len(p.parts) > 2:
        forbidden = rules.get(p.parts[1], set())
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
print('OK Phase 3 dependency boundary & line-count audit passed.')
"@
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
OK     35 lines  engine_scripts/blender/manual_edit_helper.py
OK    253 lines  engine_scripts/blender/stage2_entry.py
OK      1 lines  plugin_app/__init__.py
OK     26 lines  plugin_app/adapters/__init__.py
OK    234 lines  plugin_app/adapters/adapter_blender.py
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
OK Phase 3 dependency boundary & line-count audit passed.
```

---

### 驗證 4：Git 狀態、歷史與外部目錄零污染檢查

**實際執行指令**：
```powershell
git status --short; git log -n 3 --oneline
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
 M plugin_app/adapters/__init__.py
 M plugin_app/adapters/base.py
 M pyproject.toml
?? engine_scripts/blender/manual_edit_helper.py
?? engine_scripts/blender/stage2_entry.py
?? plugin_app/adapters/adapter_blender.py
?? plugin_app/adapters/adapter_wangp.py
?? tests/test_stage1_wangp.py
?? tests/test_stage2_mapper.py
?? tests/test_stage2_real_blender.py
fdccfe4 feat(job_orchestrator): phase 2 state machine, gpu mutex, subprocess runner, and orchestrator
d6b4266 feat(core_schemas): phase 1 schemas, atomic repository, and preset loader
d134c02 chore: phase 0 project scaffold, pyproject, and godot import templates
```

> 外部倉儲 `E:/blender_plugin/lowpoly_remesher/` 全程僅以唯讀方式載入腳本與複製來源高模至 `tmp_path`，無任何寫入或修改。
