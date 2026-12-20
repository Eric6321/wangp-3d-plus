# Phase 1 驗證報告：模組 1 — `core_schemas`（契約與倉儲層）

- **執行日期**：2026-12-20
- **倉儲根目錄**：`D:/wangp-3d-plus`
- **前置提交（Phase 0）**：`d134c02` — `chore: phase 0 project scaffold, pyproject, and godot import templates`（僅本機 commit，未 push）
- **Phase 1 狀態**：**`PASS`**（本階段變更尚未 commit，待人工確認後再推進 Phase 2）

---

## 1. 執行內容摘要

1. **獨立提交 Phase 0**：將 Phase 0 全部 20 個檔案建立本機 commit `d134c02`。
2. **拆分實作 `plugin_app/core_schemas/`（7 個模組）**：
   - `enums.py`：`AssetCategory`, `PipelineStage`, `JobStatus`, `RemeshEngine`, `RiggerEngine`。
   - `configs.py`：`PathsConfig`, `ExecutionConfig`, `BlenderRuntimeConfig`, `GodotRuntimeConfig`, `RuntimeEnvConfig`（皆 `frozen=True, extra="forbid"`）與 `Stage1Config`, `Stage2Config`, `Stage3Config`, `Stage4BConfig`, `CategoryPresetConfig`, `PresetsFileConfig`。
   - `reports.py`：`RawMeshMetrics`, `Stage2MetricsReport`, `RigReport`, `LodSnapshotMetric`, `GodotLodReport`（失敗 Gate 允許計數欄位為 `0`）。
   - `manifest.py`：`ArtifactPaths`, `StageReports`, `ErrorRecord`, `AssetManifest`（含 `active_delivery_glb()`）, `AssetSummary`（含 `from_manifest()`）, `AdapterResult`。
   - `repository.py`：`ManifestRepository`（`sanitize_slug`, `generate_asset_id`, `create_workspace`, `save_atomic` 含 `.tmp` + `flush()` + `os.fsync()` + `os.replace()`, `load`, `list_summaries` 含損毀 Manifest 容錯與 `updated_at` 降冪排序）。
   - `preset_loader.py`：`PresetLoader`（`load_runtime_env`, `load_presets`, `get_category_preset`, `check_runtime_paths`, `require_paths_for_stage`）。
   - `__init__.py`：統一匯出所有公開類別與列舉（`__all__`）。
3. **撰寫單元測試 `tests/test_core_schemas.py`**：使用 `tmp_path` 隔離檔案系統，共 32 項測試全部通過。
4. **附帶唯讀探測 `E:/blender_plugin/lowpoly_remesher`**：確認其下包含 `scripts/blender/`、`assets_raw/`（真實高模 `.glb`）、`assets_ready/` 與既有批次檔，為 Phase 3 橋接鋪路。

---

## 2. 產出與修改檔案清單（含大小與行數）

| 狀態 | 檔案路徑 | 行數 | 大小 |
| --- | --- | ---: | ---: |
| Modified | `plugin_app/core_schemas/__init__.py` | 77 | 1,554 bytes |
| Added | `plugin_app/core_schemas/enums.py` | 45 | 1,029 bytes |
| Added | `plugin_app/core_schemas/configs.py` | 149 | 4,970 bytes |
| Added | `plugin_app/core_schemas/reports.py` | 70 | 2,135 bytes |
| Added | `plugin_app/core_schemas/manifest.py` | 107 | 3,675 bytes |
| Added | `plugin_app/core_schemas/repository.py` | 144 | 5,591 bytes |
| Added | `plugin_app/core_schemas/preset_loader.py` | 77 | 2,757 bytes |
| Added | `tests/test_core_schemas.py` | 334 | 14,110 bytes |
| Added | `docs/reports/PHASE_1_REPORT.md` | — | 本報告 |

---

## 3. 強制實機驗證紀錄（未刪改原文輸出）

### 驗證 1：執行 pytest 單元測試

**實際執行指令**：
```powershell
pytest -v tests/test_core_schemas.py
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
collecting ... collected 32 items

tests/test_core_schemas.py::TestYamlPresetLoading::test_load_real_runtime_env_example PASSED [  3%]
tests/test_core_schemas.py::TestYamlPresetLoading::test_load_real_presets_all_five_categories PASSED [  6%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_extra_fields_forbidden[<lambda>0] PASSED [  9%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_extra_fields_forbidden[<lambda>1] PASSED [ 12%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_extra_fields_forbidden[<lambda>2] PASSED [ 15%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_extra_fields_forbidden[<lambda>3] PASSED [ 18%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_extra_fields_forbidden[<lambda>4] PASSED [ 21%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_extra_fields_forbidden[<lambda>5] PASSED [ 25%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_extra_fields_forbidden[<lambda>6] PASSED [ 28%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_extra_fields_forbidden[<lambda>7] PASSED [ 31%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_extra_fields_forbidden[<lambda>8] PASSED [ 34%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_runtime_env_config_is_frozen PASSED [ 37%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_stage1_external_import_requires_source_path PASSED [ 40%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_stage4b_invalid_distances_rejected[bad_distances0] PASSED [ 43%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_stage4b_invalid_distances_rejected[bad_distances1] PASSED [ 46%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_stage4b_invalid_distances_rejected[bad_distances2] PASSED [ 50%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_stage4b_invalid_distances_rejected[bad_distances3] PASSED [ 53%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_stage4b_invalid_distances_rejected[bad_distances4] PASSED [ 56%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_stage4b_invalid_distances_rejected[bad_distances5] PASSED [ 59%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_stage4b_distances_sorted_automatically PASSED [ 62%]
tests/test_core_schemas.py::TestContractNegativeValidation::test_failed_gate_reports_allow_zero_counts PASSED [ 65%]
tests/test_core_schemas.py::TestAssetManifestRouting::test_active_delivery_glb_branching PASSED [ 68%]
tests/test_core_schemas.py::TestManifestRepository::test_sanitize_slug[Vampire Knight!! #01-vampire_knight_01] PASSED [ 71%]
tests/test_core_schemas.py::TestManifestRepository::test_sanitize_slug[  ---Iron__Sword---  -iron_sword] PASSED [ 75%]
tests/test_core_schemas.py::TestManifestRepository::test_sanitize_slug[\u5438\u8840\u9b3c\u9a0e\u58eb-asset] PASSED [ 78%]
tests/test_core_schemas.py::TestManifestRepository::test_sanitize_slug[!!!@@@###-asset] PASSED [ 81%]
tests/test_core_schemas.py::TestManifestRepository::test_sanitize_slug[\u89d2\u8272 Hero-02 \u6e2c\u8a66-hero_02] PASSED [ 84%]
tests/test_core_schemas.py::TestManifestRepository::test_generate_asset_id_format PASSED [ 87%]
tests/test_core_schemas.py::TestManifestRepository::test_create_workspace_and_save_atomic_roundtrip PASSED [ 90%]
tests/test_core_schemas.py::TestManifestRepository::test_load_missing_raises_file_not_found PASSED [ 93%]
tests/test_core_schemas.py::TestManifestRepository::test_list_summaries_sorted_desc_and_corrupted_resilience PASSED [ 96%]
tests/test_core_schemas.py::TestPresetLoaderRuntimeChecks::test_check_runtime_paths_and_require_paths_for_stage PASSED [100%]

============================== warnings summary ===============================
C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages\anyio\pytest_plugin.py:14
  C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages\anyio\pytest_plugin.py:14: PytestRemovedIn10Warning: _pytest.python.CallSpec2 has been renamed to CallSpec.
  The CallSpec2 alias will be removed in pytest 10.
  Update imports to use CallSpec instead.
  See https://docs.pytest.org/en/stable/deprecations.html#callspec2-renamed
    from _pytest.python import CallSpec2

-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
======================== 32 passed, 1 warning in 0.43s ========================
```

---

### 驗證 2：依賴邊界與單檔行數稽核

**實際執行指令**：
```powershell
python -c @"
import ast
from pathlib import Path

forbidden = {'schemas', 'bpy', 'torch', 'gradio', 'job_orchestrator', 'adapters', 'controller', 'frontend'}
core_files = sorted(Path('plugin_app/core_schemas').glob('*.py'))
assert core_files, 'No files in plugin_app/core_schemas'

for p in core_files:
    text = p.read_text(encoding='utf-8')
    lines = len(text.splitlines())
    assert lines <= 650, f'Line limit exceeded: {p} ({lines} lines)'
    tree = ast.parse(text, filename=str(p))
    for node in ast.walk(tree):
        mods = []
        if isinstance(node, ast.Import):
            mods = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods = [node.module]
        for m in mods:
            parts = set(m.split('.'))
            hit = parts & forbidden
            assert not hit, f'Forbidden import {m} in {p}'
    tag = 'WARN' if lines > 500 else 'OK  '
    print(f'{tag} {lines:4d} lines  {p.as_posix()}')
print('OK core_schemas dependency & line-count audit passed.')
"@
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
OK     77 lines  plugin_app/core_schemas/__init__.py
OK    149 lines  plugin_app/core_schemas/configs.py
OK     45 lines  plugin_app/core_schemas/enums.py
OK    107 lines  plugin_app/core_schemas/manifest.py
OK     77 lines  plugin_app/core_schemas/preset_loader.py
OK     70 lines  plugin_app/core_schemas/reports.py
OK    144 lines  plugin_app/core_schemas/repository.py
OK core_schemas dependency & line-count audit passed.
```

---

### 驗證 3：唯讀探測 `E:/blender_plugin/lowpoly_remesher` 實際結構

**實際執行指令**：
```powershell
python -c @"
from pathlib import Path
root = Path('E:/blender_plugin/lowpoly_remesher')
if not root.exists():
    print('MISS', root)
else:
    for p in sorted(root.rglob('*')):
        rel = p.relative_to(root)
        if len(rel.parts) <= 2 and '.git' not in rel.parts and '__pycache__' not in rel.parts:
            print(('DIR ' if p.is_dir() else 'FILE'), rel.as_posix())
"@
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
DIR  assets_raw
FILE assets_raw/2026-12-05-23h06m29s_seed1234_human_blademaster.glb
FILE assets_raw/2026-12-05-23h07m22s_seed1234_human_footman.glb
FILE assets_raw/2026-12-05-23h08m10s_seed1234_human_paladin.glb
FILE assets_raw/2026-12-05-23h08m49s_seed1234_human_peasant.glb
FILE assets_raw/2026-12-05-23h09m37s_seed1234_human_rifleman.glb
FILE assets_raw/2026-12-05-23h10m28s_seed1234_human_ziwei_master.glb
FILE assets_raw/2026-12-05-23h11m14s_seed1234_human_altar.glb
FILE assets_raw/2026-12-05-23h12m20s_seed1234_human_barracks.glb
FILE assets_raw/2026-12-05-23h13m21s_seed1234_human_blacksmith.glb
FILE assets_raw/2026-12-05-23h14m20s_seed1234_human_house.glb
FILE assets_raw/2026-12-05-23h15m30s_seed1234_human_town_hall.glb
FILE assets_raw/2026-12-05-23h16m24s_seed1234_blood_claw.glb
FILE assets_raw/2026-12-05-23h17m11s_seed1234_blood_gunner.glb
FILE assets_raw/2026-12-05-23h17m54s_seed1234_blood_hunter_akiko.glb
FILE assets_raw/2026-12-05-23h18m41s_seed1234_blood_judge_erik.glb
FILE assets_raw/2026-12-05-23h19m27s_seed1234_blood_mech_alchemist.glb
FILE assets_raw/2026-12-05-23h20m09s_seed1234_blood_worker.glb
FILE assets_raw/2026-12-05-23h21m17s_seed1234_blood_alchemist_lab.glb
FILE assets_raw/2026-12-05-23h22m09s_seed1234_blood_altar.glb
FILE assets_raw/2026-12-05-23h23m10s_seed1234_blood_barracks.glb
FILE assets_raw/2026-12-05-23h24m01s_seed1234_blood_house.glb
FILE assets_raw/2026-12-05-23h24m57s_seed1234_blood_town_hall.glb
FILE assets_raw/2026-12-05-23h25m50s_seed1234_yokai_archer.glb
FILE assets_raw/2026-12-05-23h26m39s_seed1234_yokai_bronze_shrine_maiden.glb
FILE assets_raw/2026-12-05-23h27m43s_seed1234_yokai_celestial_fox.glb
FILE assets_raw/2026-12-05-23h28m30s_seed1234_yokai_oni.glb
FILE assets_raw/2026-12-05-23h29m15s_seed1234_yokai_worker.glb
FILE assets_raw/2026-12-05-23h30m05s_seed1234_yokai_yaksha_king.glb
FILE assets_raw/2026-12-05-23h31m12s_seed1234_yokai_altar.glb
FILE assets_raw/2026-12-05-23h32m15s_seed1234_yokai_barracks.glb
FILE assets_raw/2026-12-05-23h33m27s_seed1234_yokai_house.glb
FILE assets_raw/2026-12-05-23h34m31s_seed1234_yokai_spirit_forge.glb
FILE assets_raw/2026-12-05-23h35m44s_seed1234_yokai_town_hall.glb
DIR  assets_ready
FILE assets_ready/2026-12-05-22h20m19s_seed1234_human_blademaster.glb
FILE assets_ready/2026-12-05-23h06m29s_seed1234_human_blademaster.glb
FILE assets_ready/2026-12-05-23h07m22s_seed1234_human_footman.glb
FILE assets_ready/2026-12-05-23h08m10s_seed1234_human_paladin.glb
FILE assets_ready/2026-12-05-23h08m49s_seed1234_human_peasant.glb
FILE assets_ready/2026-12-05-23h09m37s_seed1234_human_rifleman.glb
FILE assets_ready/2026-12-05-23h11m14s_seed1234_human_altar.glb
FILE assets_ready/2026-12-05-23h12m20s_seed1234_human_barracks.glb
FILE assets_ready/2026-12-05-23h13m21s_seed1234_human_blacksmith.glb
FILE assets_ready/2026-12-05-23h14m20s_seed1234_human_house.glb
FILE assets_ready/2026-12-05-23h15m30s_seed1234_human_town_hall.glb
FILE assets_ready/2026-12-05-23h16m24s_seed1234_blood_claw.glb
FILE assets_ready/2026-12-05-23h17m11s_seed1234_blood_gunner.glb
FILE assets_ready/2026-12-05-23h17m54s_seed1234_blood_hunter_akiko.glb
FILE assets_ready/2026-12-05-23h18m41s_seed1234_blood_judge_erik.glb
FILE assets_ready/2026-12-05-23h19m27s_seed1234_blood_mech_alchemist.glb
FILE assets_ready/2026-12-05-23h20m09s_seed1234_blood_worker.glb
FILE assets_ready/batch_report_hero.json
FILE launch_blender_studio.bat
FILE run_batch_hero.bat
FILE run_batch_unit.bat
DIR  scripts
DIR  scripts/blender
```

> **Phase 3 備註**：既有 Blender 腳本位於 `E:/blender_plugin/lowpoly_remesher/scripts/blender/`（第 3 層），進入 Phase 3 前再唯讀檢視該子目錄以對齊實際模組入口與參數介面；同時 `assets_raw/` 下已有 33 個真實高模 `.glb` 可供 Phase 3 實機驗證使用。

---

### 驗證 4：Git 狀態與歷史確認

**實際執行指令**：
```powershell
git status --short; git log -n 3 --oneline
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
 M plugin_app/core_schemas/__init__.py
?? plugin_app/core_schemas/configs.py
?? plugin_app/core_schemas/enums.py
?? plugin_app/core_schemas/manifest.py
?? plugin_app/core_schemas/preset_loader.py
?? plugin_app/core_schemas/reports.py
?? plugin_app/core_schemas/repository.py
?? tests/test_core_schemas.py
d134c02 chore: phase 0 project scaffold, pyproject, and godot import templates
f657b7a chore: pre-flight fix for gitignore, schema contracts, and agent discipline
2c38e5f docs: add initial architecture docs, configs, and core schemas
```
