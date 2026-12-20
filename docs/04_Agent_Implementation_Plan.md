# AI Coding Agent 分階段開發執行計畫（Implementation Roadmap）

本文件將 SA 與 SD 拆解為 **7 個可獨立驗證的開發階段（Phase 0 ~ Phase 6）**。Agent 必須嚴格依照階段順序實作，每完成一階段即執行對應測試並通過驗收基準，再推進下一階段。

---

## 執行紀律與反造假紅線

所有參與本專案開發與驗證的 Agent 必須嚴格遵守以下不可逾越之紀律：

1. **逐階段停等驗證**：每完成一個 Phase 必須停止推進，於 `docs/reports/PHASE_{N}_REPORT.md` 提交驗證報告，待人工確認後才可進入下一 Phase。
2. **禁止虛假測試與 Mock 冒充實機**：僅 Phase 2 協調層單元測試允許使用 Mock Adapter；Phase 3（Blender）、Phase 4（UniRig）、Phase 5（Godot 4）與 Phase 6（UI）必須針對真實本機執行檔與真實 `.glb` 執行驗證。
3. **禁止謊報通過**：若本機缺少工具、執行檔路徑不存在或驗證失敗，狀態必須誠實標記為 `BLOCKED` 或 `FAILED`，嚴禁偽造輸出、手寫假 JSON 或略過失敗斷言。
4. **強制證據附件**：每份報告必須附上「實際執行的完整指令」、「未刪改的 stdout/stderr 原文輸出」與「產出檔案清單及大小」。

---

## Phase 0：專案骨架與組態基線
**目標**：於當前倉儲根目錄（`wangp-3d-plus`）建立專案結構、依賴宣告與組態範本（禁止在倉儲內再建一層重複的專案子目錄）。
- **產出檔案**：
  - `pyproject.toml`（`pydantic>=2.0`, `pyyaml`, `pygltflib`, `pytest` 等）
  - `.gitignore`（排除 `workspaces/`, `*.pyc`, `configs/runtime_env.yaml`, `engine_scripts/godot_sandbox/.godot/`）
  - `configs/runtime_env.example.yaml`、`configs/presets.yaml`
  - `configs/godot_import_templates/static_prop.import.tmpl`、`rigged_character.import.tmpl`
- **驗收標準**：專案可透過 `pip install -e .` 安裝，目錄樹完全符合 `03_Project_Structure_and_Integration.md`。

---

## Phase 1：模組 1 — `core_schemas`（契約與倉儲層）
**目標**：實作零外部引擎依賴的資料契約、原子寫入倉儲與 YAML 預設載入器。
- **產出檔案**：
  - `plugin_app/core_schemas/enums.py`
  - `plugin_app/core_schemas/configs.py`（注意 `RuntimeEnvConfig` 須包含 `lowpoly_remesher_root: Path`）
  - `plugin_app/core_schemas/reports.py`
  - `plugin_app/core_schemas/manifest.py`
  - `plugin_app/core_schemas/repository.py`（`ManifestRepository`：產生 `{category}_{slug}_{yyyymmdd}_{4hex}`、建目錄、`.tmp` + `fsync()` + `os.replace()` 原子持久化）
  - `plugin_app/core_schemas/preset_loader.py`（`PresetLoader`：載入 `runtime_env.yaml` 與 `presets.yaml`、檢查執行檔存在性）
- **測試與驗收**：`tests/test_core_schemas.py` 通過所有 Pydantic 驗證、距離排序檢核、原子存檔與 `active_delivery_glb()` 分流測試。

---

## Phase 2：模組 2 — `job_orchestrator`（排程、狀態機與資源隔離層）
**目標**：建立 16GB VRAM 互斥鎖、Windows 進程樹終止執行器與有限狀態機。
- **產出檔案**：
  - `plugin_app/job_orchestrator/gpu_mutex.py`（`GpuMutexManager`，含冷卻等待）
  - `plugin_app/job_orchestrator/subprocess_runner.py`（`SubprocessRunner`，`CREATE_NEW_PROCESS_GROUP`、即時 stdout/stderr 串流、逾時與 `taskkill /F /T /PID`）
  - `plugin_app/job_orchestrator/state_machine.py`（`JobStateMachine` 狀態轉移白名單與前驅產物檢查）
  - `plugin_app/job_orchestrator/orchestrator.py`（`PipelineOrchestrator` 完整串接四階段、斷點續跑、異常落盤與人工精修狀態切換）
- **測試與驗收**：
  - `tests/test_state_machine.py`：非法跳級轉移必須拋出例外、斷點續跑前驅驗證通過。
  - `tests/test_gpu_mutex.py`：多執行緒爭用時嚴格序列執行，異常時 `finally` 必釋放鎖。
  - 使用 `tests/conftest.py` 的 Mock Adapter 跑通全自動流程 A、失敗續跑流程 B 與精修流程 C。

---

## Phase 3：模組 3 & 4 — `adapter_wangp` 與 `adapter_blender`（Stage 1 & Stage 2）
**目標**：完成高模輸入與 Gate 0 體檢，以及薄層橋接既有 `lowpoly_remesher` 的 Stage 2 管線。
- **產出檔案**：
  - `plugin_app/adapters/base.py`（`IModelSourceAdapter`, `IRiggerAdapter`）
  - `plugin_app/adapters/adapter_wangp.py`（支援 `wangp_generate` 與 `external_import`，`pygltflib` Gate 0 體檢）
  - `plugin_app/adapters/adapter_blender.py`（Stage 2 烘焙、Stage 3b 標準化、手動精修重檢、非阻塞 GUI 開窗）
  - `engine_scripts/blender/stage2_entry.py`（讀取 `stage2_job.json`、動態注入 `lowpoly_remesher_root`、產出 `baked.glb` / `work.blend` / `metrics_stage2.json`）
  - `engine_scripts/blender/manual_edit_helper.py`
- **測試與驗收**：`tests/test_stage2_mapper.py` 驗證 `stage2_job.json` 生成與 Gate 1 報告轉換；以測試 `.glb` 驗證外部匯入 + Stage 2 實機輸出通過 Gate 0 & Gate 1。

---

## Phase 4：模組 5 — `adapter_unirig` 與 Stage 3b 標準化（Stage 3）
**目標**：整合獨立 Python 3.11 CUDA venv 的 UniRig 自動綁定，並以 Blender 無頭腳本確保貼圖與 Godot 座標相容。
- **產出檔案**：
  - `plugin_app/adapters/adapter_unirig.py`
  - `engine_scripts/unirig/unirig_worker.py`（點雲取樣 → Skeleton Tree GPT → Bone-Point Cross Attention → 輸出 `rigged_raw.fbx`）
  - `engine_scripts/blender/normalize_rig_for_godot.py`（從 `baked.glb` 回補 PBR 貼圖、強制 `+Y Up`、套用變換、剔除非變形骨、檢查無循環階層與負縮放、輸出純變形骨 `.glb` 與 `rig_report.json`）
  - `engine_scripts/blender/verify_manual_rig.py`
- **驗收標準**：
  - 動態角色（`unit` / `hero` / `creature`）產出之 `rigged.glb` 通過 Gate 2（`textures_preserved=True`, `has_cyclic_hierarchy=False`, `has_negative_scale=False`）。
  - 調整 `Stage3Config.seed` 重跑時不重複觸發 Stage 1 / Stage 2。

---

## Phase 5：模組 6 — `adapter_godot` 與驗證沙盒（Stage 4B）
**目標**：建置 Godot 4.7.2 專用驗證沙盒專案，實作兩段式實機 LOD 驗收與單鍵發佈。
- **產出檔案**：
  - `plugin_app/adapters/adapter_godot.py`
  - `engine_scripts/godot_sandbox/project.godot`
  - `engine_scripts/godot_sandbox/scenes/lod_inspector.tscn`（Forward+ 三點光與攝影機）
  - `engine_scripts/godot_sandbox/scripts/lod_inspector.gd`（依 `--distances` 切換攝影機距離，輸出著色圖與線框圖共 6 張 PNG，透過 `RenderingServer` 遙測實際繪製三角面數並寫入 `lod_report.json`）
- **驗收標準**：
  - Pass 1 `--headless --import` 驗證 `0 FAIL / 0 Leaks`。
  - Pass 2 離屏視窗（`-32000,-32000`）穩定輸出 6 張非黑截圖與遞減 LOD 遙測表。
  - `publish_to_project()` 正確寫入 `.glb` 與對應 `.import` 檔至目標目錄，並將狀態更新為 `PUBLISHED`。

---

## Phase 6：L1 ⇄ L2 控制器、SSE 串流與 Three.js 前端檢視器（Stage 4A & UI）
**目標**：完成 `StudioController`、安全靜態檔沙盒、Three.js 互動檢視器與 WanGP 外掛分頁組裝。
- **產出檔案**：
  - `plugin_app/controller/studio_controller.py`
  - `plugin_app/controller/sse_log_bus.py`
  - `plugin_app/controller/static_sandbox.py`
  - `plugin_app/frontend/wangp_tab.py`
  - `plugin_app/frontend/static/viewer.html`、`asset_viewer_bridge.js`、`viewer.css`
- **驗收標準**：
  - 前端可一鍵切換 `raw` / `baked` / `rigged` 並保留鏡頭視角。
  - 支援 PBR / Wireframe / Albedo / Normal / Roughness 通道切換與 `SkeletonHelper` 關節旋轉試測。
  - 右側畫廊完整顯示 6 張 Godot 4 實機截圖與 LOD 降面表，SSE 終端即時串流日誌，單鍵取消與單鍵發佈皆正常運作。
