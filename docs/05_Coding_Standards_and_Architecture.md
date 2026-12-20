# 編碼規範與最終落地架構（Coding Standards & Architecture）

本文件為 `wangp-3d-plus`（WanGP 3D Asset Studio）於 Phase 0 ～ Phase 6 落地後的正式長期治理基準。後續維護與擴充皆須嚴格遵守。

---

## 1. 分層與 Ports & Adapters 單向依賴邊界

```text
plugin.py (Wan2GP 原生外掛薄殼)
   ├── plugin_app/frontend/        (薄 Gradio View + 雙檔 Three.js Web 檢視器)
   └── plugin_app/controller/      (厚 StudioController + SSE Bus + StaticAssetSandbox + FastAPI Router)
          └── plugin_app/job_orchestrator/  (PipelineOrchestrator + JobStateMachine + GpuMutexManager + SubprocessRunner)
                 └── plugin_app/adapters/   (Ports ABC/Protocol + WanGP/Blender/UniRig/Godot Adapters)
                        └── plugin_app/core_schemas/  (零外部引擎依賴的 Pydantic v2 契約、原子倉儲與 YAML Loader)
```

| 層級目錄 | 允許依賴 | 禁止匯入（CI / AST 稽核紅線） |
| --- | --- | --- |
| `plugin_app/core_schemas/` | 標準庫、`pydantic`、`pyyaml` | `schemas`、`bpy`、`torch`、`gradio`、`fastapi`、`starlette`、`job_orchestrator`、`adapters`、`controller`、`frontend` |
| `plugin_app/adapters/` | 標準庫、`pygltflib`、`core_schemas` | `schemas`、`bpy`、`torch`、`gradio`、`fastapi`、`starlette`、`job_orchestrator`、`controller`、`frontend` |
| `plugin_app/job_orchestrator/` | 標準庫、`core_schemas`、`adapters.base` | `schemas`、`bpy`、`torch`、`gradio`、`fastapi`、`starlette`、`controller`、`frontend` |
| `plugin_app/controller/` | 標準庫、`fastapi`/`starlette`、`core_schemas`、`job_orchestrator`、`adapters` | `schemas`、`bpy`、`torch`、`gradio`、`frontend` |
| `plugin_app/frontend/` | 標準庫、`gradio`、`fastapi`/`uvicorn`（獨立模式）、`core_schemas`、`controller` | `schemas`、`bpy`、`torch`、`adapters`、`job_orchestrator`、`subprocess` |

- `plugin_app/adapters/base.py` 定義 `ISubprocessRunner` / `ISubprocessResult`（`typing.Protocol`），徹底解耦 `adapters` 與 `job_orchestrator`。
- `schemas/core_schemas_spec.py` 僅為原始規格歷史參考，所有正式程式碼與測試一律僅從 `plugin_app.core_schemas` 匯入，禁止雙份維護。

---

## 2. 介面與外掛薄殼定案

1. **Python 薄 Gradio View ＋ 厚 Controller**：
   - `plugin_app/frontend/tab_panels.py` 與 `wangp_tab.py` 僅負責版面元件組裝與事件委派至 `StudioController`，不額外引入多餘的 Python ViewModel 膠水層。
2. **Web 3D 檢視器雙檔分離**：
   - `plugin_app/frontend/static/viewer_state.js`：純狀態管理（零 DOM／Three.js 依賴），負責版本切換、鏡頭姿態保留、通道狀態與骨骼旋轉狀態。
   - `plugin_app/frontend/static/asset_viewer_bridge.js`：純 Three.js 渲染橋接（`OrbitControls`、`GLTFLoader`、`RoomEnvironment`、`SkeletonHelper`），離線時顯示明確提示不白屏。
3. **根目錄 Wan2GP 原生外掛薄殼**：
   - `plugin_info.json` 與 `plugin.py`（≤ 150 行）僅負責對接 Wan2GP `WAN2GPPlugin`（含獨立模式 `_StandalonePluginBase` 平滑降級）、接線 `vram_release_hook`、註冊 `3D Asset Studio` 分頁與掛載同源 `/studio` 路由。

---

## 3. 檔案體積與命名紀律

- **單檔行數上限**：所有 `.py`、`.js`、`.gd` 程式碼檔軟警戒 **500 行**、硬上限 **650 行**（超標即判定稽核失敗）。
- **禁止萬用雜物檔**：禁止建立 `utils.py`、`helpers.py`、`common.py`；共用邏輯須依領域職責歸屬至明確模組。
- **跨引擎參數傳遞**：Blender、UniRig、Godot 皆採 `--job-json` 或短參數＋獨立子程序隔離，避開 Windows CLI 跳脫限制並徹底隔離 VRAM。

---

## 4. 安全防禦與反造假實機驗證紀律

1. **靜態檔沙盒**：所有資產存取必經 `StaticAssetSandbox.resolve_asset_file()`，以 `Path.is_relative_to()` 與副檔名白名單阻擋 `../`、`%2e%2e%2f`、絕對路徑、Windows 磁碟機代號與符號連結逃逸。
2. **16GB VRAM 互斥與 Windows 進程樹終止**：GPU 重載階段必經 `GpuMutexManager.hold()`（含退出冷卻）；子程序以 `CREATE_NEW_PROCESS_GROUP` 啟動，逾時或取消以 `taskkill /F /T /PID` 清除整棵進程樹。
3. **原子化 Manifest 持久化**：`ManifestRepository.save_atomic()` 必經 `.tmp` → `flush()` → `os.fsync()` → `os.replace()`。
4. **反造假驗證紅線**：
   - 嚴禁以 Mock 冒充 Blender / UniRig / Godot / 瀏覽器實機測試。
   - 缺少本機工具或二進位檔時，狀態必須誠實標記 `BLOCKED` 或 `NOT_RUN`，嚴禁手寫假產出檔或跳過斷言宣稱通過。
