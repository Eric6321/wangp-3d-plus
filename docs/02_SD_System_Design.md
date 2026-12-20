# WanGP 3D 資產自動化產線外掛 — 系統設計文件（SD v1.0）

- **系統名稱**：WanGP 3D Asset Studio（WanGP 3D 資產自動化產線外掛）
- **文件版本**：v1.0（對應 SA v1.0 基線）
- **實作技術棧**：Python 3.10+（Pydantic v2、FastAPI／Gradio）、Blender 4.2.1 LTS（OPTIX）、UniRig（獨立 Python 3.11 CUDA venv）、Godot 4.7.2（Forward+）、Three.js（ES Module）

---

## 1. 模組相依拓撲與四項關鍵工程防禦

### 1.1 嚴格單向依賴規則（禁止循環引用）

| 層級 | 模組名稱 | 允許依賴的模組 | 職責邊界 |
| --- | --- | --- | --- |
| **介面層** | `studio_controller`（UI Facade） | `job_orchestrator`、`core_schemas` | 綁定 WanGP 外掛事件、提供靜態檔案與 SSE 日誌串流、轉發指令 |
| **協調層** | `job_orchestrator` | `adapter_*`、`core_schemas` | 任務 FSM、斷點續跑決策、全域 `GPU_LOCK`、子程序生命週期與日誌收集 |
| **轉接層** | `adapter_wangp`、`adapter_blender`、`adapter_unirig`、`adapter_godot` | 僅限 `core_schemas` | 將設定轉譯為本機 CLI 子程序、執行品質閘門解析、回傳標準 `AdapterResult` |
| **契約層** | `core_schemas` | 無（僅依賴 Pydantic 與標準庫） | 定義所有 Enum、Config、Report、Manifest Schema 與原子讀寫倉儲 |

### 1.2 四項關鍵工程防禦設計
1. **原子化 Manifest 持久化（Atomic Persistence）**：寫入同目錄 `asset_manifest.json.tmp` → `fsync()` → `os.replace()` 原子替換。
2. **Windows 進程樹徹底終止（Process Tree Termination）**：以 `CREATE_NEW_PROCESS_GROUP` 啟動子程序；逾時或取消時執行 `taskkill /F /T /PID {pid}` 銷毀子進程樹。
3. **跨引擎零共享依賴（Zero Shared Runtime）**：路徑集中於 `configs/runtime_env.yaml`，WanGP 主環境不直接 `import bpy` 或 UniRig 的 `torch`。
4. **檔案路徑安全白名單（Static Asset Sandbox）**：前端靜態資源僅能存取 `workspaces/{asset_id}/` 下的受控端點。

---

## 2. 六大核心模組類別與介面設計

> 完整 Pydantic v2 資料契約程式碼請見 `schemas/core_schemas_spec.py`。

### 2.1 模組一：`core_schemas`（契約與倉儲層）
- **`ManifestRepository`**：`create_workspace(category, name)`、`load(asset_id) -> AssetManifest`、`save_atomic(manifest)`、`list_summaries() -> list[AssetSummary]`。負責產生 `{category}_{slug}_{yyyymmdd}_{4hex}`、建立 `01_raw`~`04_godot_verify` 子目錄與原子存檔。
- **`PresetLoader`**：`load_runtime_env() -> RuntimeEnvConfig`、`get_stage2_preset(name) -> Stage2Config`。載入 YAML 並於啟動時驗證所有外部執行檔存在性。

### 2.2 模組二：`job_orchestrator`（排程、狀態機與資源隔離層）
- **`GpuMutexManager`**：`acquire(job_id, stage, timeout=-1)`、`release()`（含 `cooldown_sec` 冷卻等待）、`current_holder()`。
- **`SubprocessRunner`**：`run(cmd, cwd, log_file, timeout_sec, cancel_event, on_log, env_overrides) -> tuple[int, float, bool]`、`kill_process_tree(pid)`。
- **`JobStateMachine`**：維護 `ALLOWED_TRANSITIONS` 合法狀態轉移表，提供 `transition(manifest, target)` 與 `validate_stage_prerequisites(manifest, stage)`。
- **`PipelineOrchestrator`**：暴露 `create_job()`、`run_from_stage()`、`cancel_active_job()`、`open_manual_edit()`、`sync_manual_edit()`、`publish_asset()`。

### 2.3 模組三：`adapter_wangp`（Stage 1 生成與高模體檢層）
- 抽象介面 `IModelSourceAdapter.acquire_raw_model(...) -> AdapterResult[tuple[Path, RawMeshMetrics]]`。
- `WanGPAdapter`：支援 `wangp_generate` 與 `external_import` 兩種模式，並透過 `_inspect_raw_glb()`（`pygltflib` / `trimesh`，純 CPU）產出 Gate 0 `RawMeshMetrics`。

### 2.4 模組四：`adapter_blender`（Stage 2 烘焙、Stage 3 標準化與 GUI 接力）
- `run_retopo_and_bake(...) -> AdapterResult[tuple[Path, Path, Stage2MetricsReport]]`：透過 `stage2_entry.py` 橋接既有 `lowpoly_remesher`，產出 `baked.glb`、`work.blend` 與 Gate 1 報告。
- `normalize_rigged_asset(...) -> AdapterResult[RigReport]`：呼叫 `normalize_rig_for_godot.py`，補齊遺失之 PBR 貼圖、修正 `+Y Up`、套用變換、濾除非變形骨、檢查無循環階層與無負縮放，產出純變形骨 `.glb` 與 Gate 2 報告。
- `verify_manual_rig_glb(...) -> AdapterResult[RigReport]`：人工精修回存後重跑 Gate 2。
- `launch_manual_edit_gui(work_blend, target_export_glb) -> int`：非阻塞啟動 Blender GUI（不佔用 `GPU_LOCK`）。

### 2.5 模組五：`adapter_unirig`（Stage 3 自動骨架與權重綁定層）
- 抽象介面 `IRiggerAdapter.predict_rig_and_skin(...) -> AdapterResult[Path]`。
- `UniRigAdapter`：於獨立 Python 3.11 CUDA venv 呼叫 `engine_scripts/unirig/unirig_worker.py`（點雲取樣 → Skeleton Tree GPT → Bone-Point Cross Attention → 輸出 `rigged_raw.fbx`），子程序結束即釋放全部 VRAM。

### 2.6 模組六：`adapter_godot`（Stage 4B 兩段式實機 LOD 驗收與發佈層）
- `verify_and_capture_lod(...) -> AdapterResult[GodotLodReport]`：
  - **前置**：清空沙盒暫存與 `.godot/imported` 快取，複製最終 `.glb` 至 `res://staging/{slug}.glb`。
  - **Pass 1（無頭匯入與 LOD 編譯）**：`godot --headless --path {sandbox} --import --quit`，正則解析 stdout/stderr 統計 FAIL 與 ObjectDB/RID Leaks（要求 `0 FAIL / 0 Leaks`）。
  - **Pass 2（離屏實機 Forward+ 渲染與截圖）**：`godot --path {sandbox} --windowed --position -32000,-32000 --resolution 1024x1024 res://scenes/lod_inspector.tscn -- --glb=res://staging/{slug}.glb --out={output_dir} --slug={slug} --distances=2,15,40 --lod-threshold=1.0`，產出 6 張 PNG + `lod_report.json`。
- `publish_to_project(...) -> Path`：複製最終 `.glb` 並依範本產生乾淨 `.import` 檔至目標遊戲專案。

---

## 3. 前後端控制器與 Three.js 檢視器通訊介面（L1 ⇄ L2）

### 3.1 StudioController 端點契約

| 操作名稱 | 路由／介面簽章 | 輸入契約 | 輸出契約 | 備註 |
| --- | --- | --- | --- | --- |
| 建立任務 | `POST /studio/jobs` | `name`, `category`, `Stage1~4BConfig` | `AssetManifest` | 同步建立目錄與初始 Manifest |
| 查詢任務清單 | `GET /studio/jobs` | 無 | `list[AssetSummary]` | 左側歷史資產列表使用 |
| 取得任務詳情 | `GET /studio/jobs/{asset_id}` | `asset_id` | `AssetManifest` | 含各階段 Gate 報告與截圖 URL |
| 啟動／續跑管線 | `POST /studio/jobs/{asset_id}/run` | `start_stage`, `stop_after` | `job_accepted` | 非同步背景執行，前端訂閱進度 |
| 即時日誌串流 | `GET /studio/jobs/{asset_id}/logs/stream` | `asset_id` | `text/event-stream (SSE)` | 串流子程序 stdout 與狀態變更事件 |
| 取消任務 | `POST /studio/jobs/{asset_id}/cancel` | `asset_id` | `cancelled: bool` | 觸發 `cancel_event` 與 `kill_process_tree` |
| 開啟手動精修 | `POST /studio/jobs/{asset_id}/manual-edit/open` | `asset_id` | `pid: int, status` | 喚起 Blender GUI（不鎖 GPU） |
| 同步精修回存 | `POST /studio/jobs/{asset_id}/manual-edit/sync` | `asset_id` | `AssetManifest` | 掃描更新檔並重跑 Gate 2 檢核 |
| 單鍵發佈專案 | `POST /studio/jobs/{asset_id}/publish` | `target_project_dir`, `relative_subdir` | `AssetManifest` | 狀態轉移至 `PUBLISHED` |
| 受控靜態檔案 | `GET /studio/assets/{asset_id}/{rel_path}` | 白名單內相對路徑 | `.glb` / `.png` 串流 | 供 Three.js 與 Godot 截圖畫廊載入 |

### 3.2 Three.js 檢視器元件契約（`AssetViewerBridge`）
- **State**：`modelUrl`（切換版本保留 OrbitControls 鏡頭矩陣）、`renderMode`（`pbr` / `wireframe` / `albedo` / `normal` / `roughness`）、`showSkeleton`（切換 `THREE.SkeletonHelper`）、`envRotationDeg`。
- **Events**：`onModelLoaded(metrics)`、`onBoneSelected(boneName)`（X/Y/Z 滑桿即時旋轉 `THREE.Bone.rotation` + `resetAllBones()`）。

---

## 4. 三大核心時序流程

### 流程 A：動態角色全自動產線（Stage 1 → Stage 4B 閉環）
1. 建立隔離工作區與 `asset_manifest.json`（`CREATED`），前端建立 SSE 連線。
2. **Stage 1**：取得 `GPU_LOCK`（生成模式）→ 輸出 `01_raw/{slug}_raw.glb` → Gate 0 → 釋放鎖 → `GENERATED`。
3. **Stage 2**：取得 `GPU_LOCK`（逾時 300s）→ Blender 無頭重拓撲與 OPTIX 烘焙 → 輸出 `baked.glb`、`work.blend`、`metrics_stage2.json` → 冷卻 1.5s 釋放鎖 → Gate 1 → `OPTIMIZED`（若靜態資產直接跳至步驟 6）。
4. **Stage 3a**：取得 `GPU_LOCK`（逾時 240s）→ UniRig 獨立 Python 3.11 venv 輸出 `03_rigged/{slug}_rigged_raw.fbx` → 退出釋放 VRAM 與鎖。
5. **Stage 3b**：純 CPU Blender 無頭標準化 → 輸出 `03_rigged/{slug}_rigged.glb` 與 `rig_report.json`（Gate 2）→ `RIGGED`。
6. **Stage 4B**：Pass 1 無頭 `--import`（0 FAIL / 0 Leaks）→ 取得 `GPU_LOCK`（逾時 120s）執行 Pass 2 離屏 Forward+ 渲染 6 張截圖 + `lod_report.json`（Gate 3）→ `VERIFIED`。
7. 人工審核通過 → 單鍵發佈至目標專案 → `PUBLISHED`。

### 流程 B：異常、逾時中止與斷點續跑
1. 偵測取消、逾時、非 0 退出碼或 `gate_passed == False`。
2. `SubprocessRunner` 執行 `taskkill /F /T /PID`；`finally` 無條件釋放 `GPU_LOCK` 並冷卻。
3. 保留 `last_valid_status`，寫入 `last_error`，原子存檔並轉為 `FAILED`。
4. 使用者調參後點「從失敗階段重跑」：檢核前驅產物存在後直接由 `FAILED` 轉入該階段執行，不重跑已完成階段。

### 流程 C：Blender / Auto-Rig Pro 人工精修接力
1. 使用者點「在 Blender 精修」→ 非阻塞開啟 `work.blend`（不佔用 `GPU_LOCK`）→ `MANUAL_EDITING`。
2. 於 Blender 使用 ARP 重綁或刷權重，匯出覆寫 `03_rigged/{slug}_rigged.glb`。
3. 回到 WanGP 點「同步精修檔」→ 檢查時間戳並背景執行 `verify_manual_rig_glb()`（標記 `is_manual_edited = True`）→ 通過回 `RIGGED`，否則 `FAILED` 並提示缺失項。
4. 直接點擊「執行 Godot 4 LOD 驗收」續跑至 `VERIFIED`。
