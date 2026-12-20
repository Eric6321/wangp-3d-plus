# WanGP 3D Asset Studio (`wangp-3d-plus`)

**WanGP 3D Asset Studio** 是面向遊戲開發的端對端 3D 資產自動化產線外掛，串聯 **高模匯入／生成（Stage 1） → Blender 4.2.1 OPTIX 重拓撲與 PBR 烘焙（Stage 2） → UniRig 自動骨架綁定與 Blender Godot 標準化（Stage 3） → Godot 4.7.2 兩段式實機 LOD 驗收與單鍵發佈（Stage 4B）**，並內建雙檔分離的 **Three.js Web 3D 檢視器**、**Gradio 控制台** 與 **Wan2GP 原生外掛薄殼**。

---

## 系統架構與實際目錄結構

```text
wangp-3d-plus/
├── AGENTS.md                           # AI Agent 維護導讀與工程紅線
├── pyproject.toml                      # PEP 621 依賴宣告（核心 / ui / dev）與 pytest markers
├── plugin_info.json                    # Wan2GP 原生外掛中繼資訊
├── plugin.py                           # Wan2GP 原生外掛薄殼（含獨立降級與 VRAM 釋放掛鉤）
├── configs/
│   ├── runtime_env.example.yaml        # 本機工具路徑範本（請複製為 runtime_env.yaml）
│   ├── presets.yaml                    # prop / building / unit / hero / creature 預算預設
│   └── godot_import_templates/         # static_prop / rigged_character .import 範本
├── plugin_app/
│   ├── core_schemas/                   # 模組 1：Pydantic v2 契約、原子倉儲與 YAML Loader
│   ├── job_orchestrator/               # 模組 2：FSM 狀態機、16GB GPU 互斥鎖、進程樹執行器與排程器
│   ├── adapters/                       # 模組 3~6：WanGP / Blender / UniRig / Godot 轉接器與 ABC Port
│   ├── controller/                     # L1<->L2 控制層：StudioController、SSE Bus、靜態檔沙盒、FastAPI Router
│   └── frontend/                       # 薄 Gradio Tab（wangp_tab / tab_panels）與 Three.js 檢視器（static/）
├── engine_scripts/
│   ├── blender/                        # stage2_entry, normalize_rig_for_godot, verify_manual_rig, manual_edit_helper
│   ├── unirig/                         # unirig_worker.py（獨立 Python 3.11 CUDA venv 推論包裝）
│   └── godot_sandbox/                  # 專用 Godot 4.7.2 Forward+ LOD 驗證沙盒專案
├── tests/                              # 單元測試與各引擎實機 E2E 測試套件
└── docs/                               # SA、SD、架構規範（05）與各階段實機驗證報告（reports/）
```

---

## 快速啟動指南

### 1. 安裝依賴
```powershell
pip install -e ".[ui,dev]"
```

### 2. 設定本機執行環境
複製範本並依本機實際安裝路徑調整（`configs/runtime_env.yaml` 已加入 `.gitignore`，不會進入版控）：
```powershell
Copy-Item configs/runtime_env.example.yaml configs/runtime_env.yaml
```
> **Stage 3a UniRig 備註**：UniRig 須另行於獨立 Python 3.11 CUDA 虛擬環境安裝並下載模型權重，再於 `configs/runtime_env.yaml` 填入 `unirig_python_exe` 與 `unirig_repo_root` 後即可啟用全自動骨架推論；未安裝時系統仍可完整運作 Stage 1、Stage 2、Blender 人工精修接力（Stage 3b）與 Godot 4 LOD 驗收（Stage 4B）。

### 3. 獨立模式一鍵啟動（Standalone Web UI）
```powershell
python -m plugin_app.frontend.wangp_tab
```
啟動後開啟瀏覽器前往 `http://127.0.0.1:7865/`，即可操作完整 Gradio 控制台、同源 Three.js 互動檢視器、Godot 4 實機 LOD 畫廊與即時日誌。

### 4. 掛載至 Wan2GP 主程式
1. 將本倉儲置於 Wan2GP 的 `plugins/wangp-3d-plus/`，並於 Wan2GP 相同 Python 環境執行 `pip install -e .`。
2. Wan2GP 啟動時會自動讀取 `plugin_info.json` 並載入 `plugin.py`（`WanGP3DStudioPlugin`）：
   - `setup_ui()`：註冊 `3D Asset Studio` 原生 Gradio 分頁，並自動接線主程式 `unload_model` / `free_vram` 作為 `vram_release_hook`。
   - `mount_routes(fastapi_app)`：將 `/studio/*` API 與靜態 Three.js 檢視器掛載至同源 FastAPI 實例。

---

## 分層測試與實機 E2E 指令清單

```powershell
# 1. 全量單元測試（涵蓋 Phase 1 ~ Phase 6，無需外部 3D 引擎）
pytest -v -m "not real_blender and not real_unirig and not real_godot and not real_ui and not real_browser"

# 2. 真實 Blender 4.2.1 LTS + OPTIX 重拓撲烘焙 E2E（Stage 1 -> Stage 2）
pytest -v -s tests/test_stage2_real_blender.py

# 3. 真實 Blender 4.2.1 LTS 骨架標準化與人工精修 Gate 2 E2E（Stage 3b）
pytest -v -s tests/test_stage3_real_blender_rig.py

# 4. 真實 Godot 4.7.2 Forward+ 兩段式 LOD 遙測、截圖與發佈 E2E（Stage 4B）
pytest -v -s tests/test_stage4b_real_godot.py

# 5. 真實本地伺服器 HTTP / GLB / SSE / 路徑穿越防禦 E2E
pytest -v -s tests/test_live_server_e2e.py

# 6. 真實 Chromium Playwright 瀏覽器（Gradio 6 + Three.js 檢視器）E2E
pytest -v -s tests/test_browser_viewer_e2e.py

# 7. 真實 UniRig 獨立 CUDA venv E2E（需先配置本機 UniRig 環境）
pytest -v -s tests/test_stage3_real_unirig.py
```

---

## 設計文件與階段驗證報告
- [01_SA_Requirements_and_Architecture.md](docs/01_SA_Requirements_and_Architecture.md)
- [02_SD_System_Design.md](docs/02_SD_System_Design.md)
- [03_Project_Structure_and_Integration.md](docs/03_Project_Structure_and_Integration.md)
- [04_Agent_Implementation_Plan.md](docs/04_Agent_Implementation_Plan.md)
- [05_Coding_Standards_and_Architecture.md](docs/05_Coding_Standards_and_Architecture.md)
- 各階段實機驗證報告：`docs/reports/PHASE_0_REPORT.md` ～ `PHASE_6_REPORT.md` 與 `RELEASE_VERIFICATION_REPORT.md`
