# WanGP 3D Asset Studio — Agent 開發計畫套件

本套件整合 **WanGP 3D 資產自動化產線外掛（WanGP 3D Asset Studio）** 的完整系統分析（SA）、系統設計（SD v1.0）、專案目錄規範、分階段 Agent 實作計畫、預設組態檔與 Pydantic v2 核心契約參考碼，供 AI Coding Agent 或開發團隊直接依序落地實作。

## 目錄結構

```text
wangp_3d_studio_dev_plan/
├── README.md                                      # 本說明檔與 Agent 開發護欄總覽
├── docs/
│   ├── 01_SA_Requirements_and_Architecture.md     # 系統分析、功能清單 (FR-01~07) 與四層解耦架構
│   ├── 02_SD_System_Design.md                     # 系統設計 (SD v1.0)、六大模組介面與三大時序流程
│   ├── 03_Project_Structure_and_Integration.md    # 完整專案目錄樹、命名隔離規則與 Stage 2 橋接設計
│   └── 04_Agent_Implementation_Plan.md            # 分階段開發任務清單 (Phase 0 ~ Phase 6) 與驗收標準
├── configs/
│   ├── runtime_env.example.yaml                   # 本機執行檔路徑、逾時與 GPU 冷卻組態範本
│   └── presets.yaml                               # prop / building / unit / hero / creature 預算預設集
└── schemas/
    └── core_schemas_spec.py                       # Pydantic v2 核心資料契約參考實作
```

## Agent 開發核心護欄（必讀）

1. **嚴格單向依賴**：`studio_controller` → `job_orchestrator` → `adapter_*` → `core_schemas`。`core_schemas` 零外部引擎依賴；嚴禁循環引用。
2. **16GB VRAM 絕對互斥**：WanGP 生成、Blender Cycles OPTIX 烘焙、UniRig CUDA 推論與 Godot Pass 2 離屏渲染皆須透過 `GpuMutexManager` 序列執行，並採子程序隔離與退出冷卻（預設 1.5 秒）。
3. **原子化 Manifest 持久化**：所有 `asset_manifest.json` 寫入皆須先寫 `.tmp`、`fsync()` 再 `os.replace()`。
4. **Windows 進程樹徹底終止**：子程序皆以 `CREATE_NEW_PROCESS_GROUP` 啟動，取消或逾時時以 `taskkill /F /T /PID {pid}` 清除整棵子進程樹。
5. **外部倉儲唯讀引用**：既有 `E:/blender_plugin/lowpoly_remesher/` 僅透過 `runtime_env.yaml` 動態注入引用，不複製原始檔進本專案。
6. **Godot 驗證隔離**：Stage 4B 嚴格分 Pass 1（`--headless --import`）與 Pass 2（離屏 Forward+ 渲染），驗證全程於 `godot_sandbox/` 進行，僅在人工觸發 `publish_asset` 時寫入目標遊戲專案。
