# AGENTS.md — WanGP 3D Asset Studio 開發與維護指南

本倉儲（`wangp-3d-plus`）為 WanGP 3D 資產自動化產線外掛，涵蓋高模匯入／生成、Blender 4.2.1 OPTIX 重拓撲與 PBR 烘焙、UniRig 綁定與 Blender 骨架標準化、Godot 4.7.2 實機 LOD 驗證沙盒，以及 Three.js ＋ Gradio 控制台。

## 必讀文件順序

修改程式碼前請依序核對以下文件：
1. `docs/05_Coding_Standards_and_Architecture.md`（單向依賴邊界、體積上限與安全紅線）
2. `docs/02_SD_System_Design.md`（六大模組介面、錯誤碼與流程 A/B/C）
3. `docs/03_Project_Structure_and_Integration.md`（目錄隔離、命名規則與 Stage 2 橋接）
4. `docs/04_Agent_Implementation_Plan.md`（分階段驗收標準與反造假報告規範）
5. `docs/reports/`（各階段最新實機驗證紀錄與已知環境狀態）

## 六條不可違反工程紅線

1. **嚴格單向依賴**：`frontend` → `controller` → `job_orchestrator` → `adapters` → `core_schemas`。`core_schemas` 零外部引擎依賴；`adapters` 禁匯入 `job_orchestrator`；`frontend` 禁直連 `adapters`/`job_orchestrator`/`subprocess`；正式碼一律從 `plugin_app.core_schemas` 匯入，禁止引用 `schemas/core_schemas_spec.py`。
2. **單檔體積與命名限制**：所有 `.py`/`.js`/`.gd` 軟警戒 500 行、硬上限 650 行；禁止建立 `utils.py`、`helpers.py`、`common.py`。
3. **16GB VRAM 互斥與進程樹回收**：GPU 重載階段必經 `GpuMutexManager.hold()`；子程序以 `CREATE_NEW_PROCESS_GROUP` 啟動，取消／逾時必以 `taskkill /F /T /PID` 清除整棵進程樹。
4. **原子持久化與沙盒防護**：`asset_manifest.json` 必經 `ManifestRepository.save_atomic()`；前端檔案存取必經 `StaticAssetSandbox`（`is_relative_to` ＋ 副檔名白名單）。
5. **外部資產唯讀與測試隔離**：嚴禁修改 `E:/blender_plugin/lowpoly_remesher/` 或在自動化測試寫入正式遊戲專案（`D:/game_center/wc4`）；測試工作區一律使用 `tmp_path`。
6. **禁止虛假驗證與謊報通過**：嚴禁以 Mock 冒充 Blender／UniRig／Godot／瀏覽器實機測試；缺少本機環境時須誠實標記 `BLOCKED` 或 `NOT_RUN`。
7. **外部主程式自動更新零侵入（永久禁令）**：整合外部主程式（如 Pinokio Wan2GP）時，嚴禁修改任何受其 Git 追蹤或會影響自動更新的檔案與核心依賴，僅能透過官方外掛目錄／忽略區與零侵入介面掛載。

## 常用驗證指令

```powershell
# 全量單元測試（無外部引擎依賴）
pytest -v -m "not real_blender and not real_unirig and not real_godot and not real_ui and not real_browser"

# 實機端對端測試（依需求單獨執行）
pytest -v -s tests/test_stage2_real_blender.py
pytest -v -s tests/test_stage3_real_blender_rig.py
pytest -v -s tests/test_stage4b_real_godot.py
pytest -v -s tests/test_live_server_e2e.py tests/test_browser_viewer_e2e.py
```
