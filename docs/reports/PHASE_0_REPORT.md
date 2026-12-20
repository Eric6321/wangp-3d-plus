# Phase 0 驗證報告：專案骨架與組態基線

- **執行日期**：2026-12-20
- **倉儲根目錄**：`D:/wangp-3d-plus`
- **前置提交（Pre-Flight Fix）**：`f657b7a` — `chore: pre-flight fix for gitignore, schema contracts, and agent discipline`（僅本機 commit，未 push）
- **Phase 0 狀態**：**`PASS`**（本階段變更尚未 commit，待人工確認後再推進 Phase 1）

---

## 1. 執行內容摘要

1. **獨立提交 Pre-Flight Fix**：僅針對 `.gitignore`、`configs/runtime_env.example.yaml`、`schemas/core_schemas_spec.py`、`docs/04_Agent_Implementation_Plan.md` 建立本機 commit `f657b7a`。
2. **對齊倉儲路徑**：將 `configs/runtime_env.example.yaml` 的 `workspaces_root`、`engine_scripts_root`、`godot_sandbox_project` 對齊為 `D:/wangp-3d-plus/...`。
3. **建立 `pyproject.toml`**：PEP 621 規格（`wangp-3d-plus`、`setuptools>=68`、`pydantic>=2.0,<3.0`、`pyyaml>=6.0`、`pygltflib>=1.16`、`dev: pytest>=8.0`、僅打包 `plugin_app*`、pytest `testpaths = ["tests"]`）。
4. **建立完整專案目錄骨架**：對齊 `docs/03_Project_Structure_and_Integration.md`，未提前實作任何 Phase 1 業務程式碼，未建立亦未追蹤 `workspaces/`。
5. **建立 Godot 4 匯入範本**：建立 `static_prop.import.tmpl` 與 `rigged_character.import.tmpl`，支援 `{{SOURCE_FILE}}` 與 `{{GENERATE_LODS}}` 佔位變數。
6. **唯讀盤點本機外部工具路徑**：完成實機存在性檢查，未修改外部系統或建立 `configs/runtime_env.yaml`。

---

## 2. 產出與修改檔案清單（含大小）

| 狀態 | 檔案路徑 | 大小 |
| --- | --- | ---: |
| Added | `pyproject.toml` | 665 bytes |
| Modified | `configs/runtime_env.example.yaml` | 1,897 bytes |
| Added | `configs/godot_import_templates/static_prop.import.tmpl` | 651 bytes |
| Added | `configs/godot_import_templates/rigged_character.import.tmpl` | 650 bytes |
| Added | `plugin_app/__init__.py` | 54 bytes |
| Added | `plugin_app/core_schemas/__init__.py` | 73 bytes |
| Added | `plugin_app/job_orchestrator/__init__.py` | 73 bytes |
| Added | `plugin_app/adapters/__init__.py` | 77 bytes |
| Added | `plugin_app/controller/__init__.py` | 66 bytes |
| Added | `plugin_app/frontend/__init__.py` | 65 bytes |
| Added | `plugin_app/frontend/static/.gitkeep` | 0 bytes |
| Added | `engine_scripts/blender/.gitkeep` | 0 bytes |
| Added | `engine_scripts/unirig/.gitkeep` | 0 bytes |
| Added | `engine_scripts/godot_sandbox/scenes/.gitkeep` | 0 bytes |
| Added | `engine_scripts/godot_sandbox/scripts/.gitkeep` | 0 bytes |
| Added | `engine_scripts/godot_sandbox/staging/.gitkeep` | 0 bytes |
| Added | `tests/__init__.py` | 44 bytes |
| Added | `tests/conftest.py` | 98 bytes |
| Added | `docs/reports/.gitkeep` | 0 bytes |
| Added | `docs/reports/PHASE_0_REPORT.md` | 本報告 |

---

## 3. 強制實機驗證紀錄（未刪改原文輸出）

### 驗證 1：Editable 安裝與套件匯入驗證

**實際執行指令 1a**：
```powershell
pip install -e ".[dev]"
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
Obtaining file:///D:/wangp-3d-plus
  Installing build dependencies: started
  Installing build dependencies: finished with status 'done'
  Checking if build backend supports build_editable: started
  Checking if build backend supports build_editable: finished with status 'done'
  Getting requirements to build editable: started
  Getting requirements to build editable: finished with status 'done'
  Preparing editable metadata (pyproject.toml): started
  Preparing editable metadata (pyproject.toml): finished with status 'done'
Requirement already satisfied: pydantic<3.0,>=2.0 in C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages (from wangp-3d-plus==0.1.0) (2.13.4)
Requirement already satisfied: pyyaml>=6.0 in C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages (from wangp-3d-plus==0.1.0) (6.0.3)
Collecting pygltflib>=1.16 (from wangp-3d-plus==0.1.0)
  Using cached pygltflib-1.16.5-py3-none-any.whl.metadata (33 kB)
Requirement already satisfied: pytest>=8.0 in C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages (from wangp-3d-plus==0.1.0) (9.2.0)
Requirement already satisfied: annotated-types>=0.6.0 in C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages (from pydantic<3.0,>=2.0->wangp-3d-plus==0.1.0) (0.8.0)
Requirement already satisfied: pydantic-core==2.46.4 in C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages (from pydantic<3.0,>=2.0->wangp-3d-plus==0.1.0) (2.46.4)
Requirement already satisfied: typing-extensions>=4.14.1 in C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages (from pydantic<3.0,>=2.0->wangp-3d-plus==0.1.0) (4.16.0)
Requirement already satisfied: typing-inspection>=0.4.2 in C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages (from pydantic<3.0,>=2.0->wangp-3d-plus==0.1.0) (0.4.2)
Collecting dataclasses-json>=0.0.25 (from pygltflib>=1.16->wangp-3d-plus==0.1.0)
  Using cached dataclasses_json-0.6.7-py3-none-any.whl.metadata (25 kB)
Requirement already satisfied: deprecated in C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages (from pygltflib>=1.16->wangp-3d-plus==0.1.0) (1.3.1)
Collecting marshmallow<4.0.0,>=3.18.0 (from dataclasses-json>=0.0.25->pygltflib>=1.16->wangp-3d-plus==0.1.0)
  Using cached marshmallow-3.26.2-py3-none-any.whl.metadata (7.3 kB)
Collecting typing-inspect<1,>=0.4.0 (from dataclasses-json>=0.0.25->pygltflib>=1.16->wangp-3d-plus==0.1.0)
  Using cached typing_inspect-0.9.0-py3-none-any.whl.metadata (1.5 kB)
Requirement already satisfied: packaging>=17.0 in C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages (from marshmallow<4.0.0,>=3.18.0->dataclasses-json>=0.0.25->pygltflib>=1.16->wangp-3d-plus==0.1.0) (26.2)
Requirement already satisfied: mypy-extensions>=0.3.0 in C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages (from typing-inspect<1,>=0.4.0->dataclasses-json>=0.0.25->pygltflib>=1.16->wangp-3d-plus==0.1.0) (1.1.0)
Requirement already satisfied: colorama>=0.4 in C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages (from pytest>=8.0->wangp-3d-plus==0.1.0) (0.4.6)
Requirement already satisfied: iniconfig>=2 in C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages (from pytest>=8.0->wangp-3d-plus==0.1.0) (2.3.1)
Requirement already satisfied: pluggy<2,>=1.6 in C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages (from pytest>=8.0->wangp-3d-plus==0.1.0) (1.7.0)
Requirement already satisfied: pygments>=2.15 in C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages (from pytest>=8.0->wangp-3d-plus==0.1.0) (2.20.0)
Requirement already satisfied: wrapt<3,>=1.10 in C:\Users\it\AppData\Local\Programs\Python\Python311\Lib\site-packages (from deprecated->pygltflib>=1.16->wangp-3d-plus==0.1.0) (2.5.2)
Using cached pygltflib-1.16.5-py3-none-any.whl (27 kB)
Using cached dataclasses_json-0.6.7-py3-none-any.whl (28 kB)
Using cached marshmallow-3.26.2-py3-none-any.whl (50 kB)
Using cached typing_inspect-0.9.0-py3-none-any.whl (8.8 kB)
Building wheels for collected packages: wangp-3d-plus
  Building editable for wangp-3d-plus (pyproject.toml): started
  Building editable for wangp-3d-plus (pyproject.toml): finished with status 'done'
  Created wheel for wangp-3d-plus: filename=wangp_3d_plus-0.1.0-0.editable-py3-none-any.whl size=4506 sha256=1eb29f9c13d126604b77575d2b9366d06d552c1a83abeb8d23a5b1f3cdc81637
  Stored in directory: C:\Users\it\AppData\Local\Temp\pip-ephem-wheel-cache-9z4uzjl0\wheels\66\d1\eb\30a80f18d573b752a42e265d7fef7e4efe7ba5f4c53a91552e
Successfully built wangp-3d-plus
Installing collected packages: typing-inspect, marshmallow, dataclasses-json, pygltflib, wangp-3d-plus

Successfully installed dataclasses-json-0.6.7 marshmallow-3.26.2 pygltflib-1.16.5 typing-inspect-0.9.0 wangp-3d-plus-0.1.0

[notice] A new release of pip is available: 26.1.1 -> 26.3.1
[notice] To update, run: python.exe -m pip install --upgrade pip
```

**實際執行指令 1b**：
```powershell
python -c "import plugin_app, plugin_app.core_schemas, plugin_app.job_orchestrator, plugin_app.adapters, plugin_app.controller, plugin_app.frontend; print('OK import plugin_app from:', plugin_app.__file__)"
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
OK import plugin_app from: D:\wangp-3d-plus\plugin_app\__init__.py
```

---

### 驗證 2：組態檔與 Godot 範本檢查

**實際執行指令**：
```powershell
python -c @"
import yaml
from pathlib import Path
from schemas.core_schemas_spec import RuntimeEnvConfig, PresetsFileConfig

env_cfg = RuntimeEnvConfig.model_validate(yaml.safe_load(open('configs/runtime_env.example.yaml', encoding='utf-8')))
presets_cfg = PresetsFileConfig.model_validate(yaml.safe_load(open('configs/presets.yaml', encoding='utf-8')))

tmpl_dir = Path('configs/godot_import_templates')
for name, preset in presets_cfg.presets.items():
    tmpl = tmpl_dir / preset.stage4b.import_template
    assert tmpl.exists() and tmpl.stat().st_size > 0, f'Missing template: {tmpl}'
    print('OK preset template:', name.value, '->', tmpl.name, f'({tmpl.stat().st_size} bytes)')
print('OK env workspaces_root:', env_cfg.paths.workspaces_root)
"@
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
OK preset template: prop -> static_prop.import.tmpl (651 bytes)
OK preset template: building -> static_prop.import.tmpl (651 bytes)
OK preset template: unit -> rigged_character.import.tmpl (650 bytes)
OK preset template: hero -> rigged_character.import.tmpl (650 bytes)
OK preset template: creature -> rigged_character.import.tmpl (650 bytes)
OK env workspaces_root: D:\wangp-3d-plus\workspaces
```

---

### 驗證 3：本機外部工具路徑探測

**實際執行指令**：
```powershell
python -c @"
import yaml
from pathlib import Path

cfg = yaml.safe_load(open('configs/runtime_env.example.yaml', encoding='utf-8'))
for k, v in cfg['paths'].items():
    p = Path(v)
    print(('EXISTS' if p.exists() else 'MISS  '), k, '->', p)

remesher = Path(cfg['paths']['lowpoly_remesher_root'])
for f in ['retopo_bake_pipeline.py', 'verify_glb_metrics.py']:
    fp = remesher / f
    print(('EXISTS' if fp.exists() else 'MISS  '), 'remesher_file', '->', fp)
"@
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
MISS   workspaces_root -> D:\wangp-3d-plus\workspaces
EXISTS engine_scripts_root -> D:\wangp-3d-plus\engine_scripts
EXISTS lowpoly_remesher_root -> E:\blender_plugin\lowpoly_remesher
EXISTS blender_exe -> C:\Program Files\Blender Foundation\Blender 4.2\blender.exe
MISS   unirig_python_exe -> E:\ai_envs\unirig_py311\Scripts\python.exe
MISS   unirig_repo_root -> E:\ai_models\UniRig
MISS   godot_exe -> E:\tools\Godot_v4.7.2\Godot_v4.7.2-stable_win64.exe
EXISTS godot_sandbox_project -> D:\wangp-3d-plus\engine_scripts\godot_sandbox
EXISTS default_publish_target -> D:\game_center\wc4
MISS   remesher_file -> E:\blender_plugin\lowpoly_remesher\retopo_bake_pipeline.py
MISS   remesher_file -> E:\blender_plugin\lowpoly_remesher\verify_glb_metrics.py
```

#### 本機外部工具盤點與後續 Phase 前置提醒
- **已就緒（`EXISTS`）**：
  - `blender_exe`：`C:\Program Files\Blender Foundation\Blender 4.2\blender.exe`
  - `lowpoly_remesher_root`：`E:\blender_plugin\lowpoly_remesher`
  - `default_publish_target`：`D:\game_center\wc4`
- **待人工確認或佈建（`MISS`）**：
  - `workspaces_root`：`D:\wangp-3d-plus\workspaces`（屬執行期自動建立目錄，Phase 0 刻意不建立）
  - **Phase 3 注意**：`E:\blender_plugin\lowpoly_remesher` 目錄存在，但根目錄下未找到 `retopo_bake_pipeline.py` 與 `verify_glb_metrics.py`（可能位於子目錄或檔名不同，進入 Phase 3 前須先盤點該目錄結構並確認實際入口）。
  - **Phase 4 注意**：`E:\ai_envs\unirig_py311\Scripts\python.exe` 與 `E:\ai_models\UniRig` 目前不存在，進入 Phase 4 實機驗證前須提供實際路徑或完成佈建。
  - **Phase 5 注意**：`E:\tools\Godot_v4.7.2\Godot_v4.7.2-stable_win64.exe` 目前不存在，進入 Phase 5 實機驗證前須確認實機 Godot 4 執行檔路徑並寫入本機 `configs/runtime_env.yaml`。

---

### 驗證 4：Git 狀態與目錄結構確認

**實際執行指令**：
```powershell
git status --short; git log -n 2 --oneline
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
 M configs/runtime_env.example.yaml
?? configs/godot_import_templates/
?? docs/reports/
?? engine_scripts/
?? plugin_app/
?? pyproject.toml
?? tests/
f657b7a chore: pre-flight fix for gitignore, schema contracts, and agent discipline
2c38e5f docs: add initial architecture docs, configs, and core schemas
```
