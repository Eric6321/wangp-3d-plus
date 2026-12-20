# 完整專案目錄樹、命名隔離規則與 Stage 2 橋接設計

## 1. 完整專案目錄樹（`wangp_3d_studio/`）

```text
wangp_3d_studio/
├── README.md
├── pyproject.toml                        # 依賴宣告（pydantic>=2, pyyaml, pygltflib 等）
├── .gitignore                            # 排除 workspaces/、*.pyc、godot_sandbox/.godot/
│
├── configs/                              # 【系統組態區】本機路徑、預算預設與匯入範本
│   ├── runtime_env.yaml                  # 本機執行檔路徑、逾時與 GPU 冷卻設定（不入版控）
│   ├── runtime_env.example.yaml          # 團隊／重裝機範本
│   ├── presets.yaml                      # prop / building / unit / hero / creature 預算預設
│   └── godot_import_templates/
│       ├── static_prop.import.tmpl       # 靜態道具預設 .import 範本（含 LOD 開啟）
│       └── rigged_character.import.tmpl  # 角色預設 .import 範本（可切換停用 LOD）
│
├── plugin_app/                           # 【外掛核心程式區】嚴格遵循 SD 單向依賴規則
│   ├── __init__.py
│   ├── core_schemas/                     # 模組 1：零引擎依賴契約層
│   │   ├── __init__.py
│   │   ├── enums.py                      # AssetCategory, PipelineStage, JobStatus, RemeshEngine
│   │   ├── configs.py                    # RuntimeEnvConfig, Stage1~4BConfig
│   │   ├── reports.py                    # RawMeshMetrics, Stage2MetricsReport, RigReport, GodotLodReport
│   │   ├── manifest.py                   # AssetManifest, ArtifactPaths, ErrorRecord, AdapterResult
│   │   ├── repository.py                 # ManifestRepository（原子寫入與工作區隔離）
│   │   └── preset_loader.py              # PresetLoader（載入 YAML 並驗證執行檔存在性）
│   │
│   ├── job_orchestrator/                 # 模組 2：排程、狀態機與資源隔離層
│   │   ├── __init__.py
│   │   ├── gpu_mutex.py                  # GpuMutexManager（16GB VRAM 全域互斥鎖與冷卻）
│   │   ├── subprocess_runner.py          # SubprocessRunner（日誌串流、逾時、Windows taskkill /T）
│   │   ├── state_machine.py              # JobStateMachine（合法狀態轉移與斷點前驅檢核）
│   │   └── orchestrator.py               # PipelineOrchestrator（主排程入口）
│   │
│   ├── adapters/                         # 模組 3～6：引擎轉接層（僅依賴 core_schemas）
│   │   ├── __init__.py
│   │   ├── base.py                       # IModelSourceAdapter, IRiggerAdapter 抽象介面
│   │   ├── adapter_wangp.py              # Stage 1：WanGP 生成 / 外部匯入 + Gate 0 體檢
│   │   ├── adapter_blender.py            # Stage 2 烘焙 / Stage 3b 標準化 / GUI 精修開窗
│   │   ├── adapter_unirig.py             # Stage 3a：UniRig 獨立 venv 推論轉接器
│   │   └── adapter_godot.py              # Stage 4B：兩段式匯入＋離屏截圖＋單鍵發佈
│   │
│   ├── controller/                       # L1 ⇄ L2 介面控制層
│   │   ├── __init__.py
│   │   ├── studio_controller.py          # 統一業務端點（建立、執行、取消、精修同步、發佈）
│   │   ├── sse_log_bus.py                # 即時日誌與狀態事件廣播（SSE）
│   │   └── static_sandbox.py             # 限縮於 workspaces/{asset_id}/ 的安全靜態檔端點
│   │
│   └── frontend/                         # WanGP 外掛 UI 與獨立 Three.js 檢視器
│       ├── wangp_tab.py                  # WanGP 外掛分頁入口與版面組裝
│       └── static/
│           ├── viewer.html               # 內嵌檢視器頁面
│           ├── asset_viewer_bridge.js    # Three.js 檢視器元件（線框、通道、SkeletonHelper）
│           └── viewer.css
│
├── engine_scripts/                       # 【引擎專用腳本區】供子程序無頭或開窗呼叫
│   ├── blender/
│   │   ├── stage2_entry.py               # 薄層入口：橋接既有 lowpoly_remesher 與 Gate 1 報告轉換
│   │   ├── normalize_rig_for_godot.py    # Stage 3b：UniRig FBX 貼圖回補、+Y Up 修正與 Gate 2 檢核
│   │   ├── verify_manual_rig.py          # 人工於 Blender/ARP 精修後的 Gate 2 重檢腳本
│   │   └── manual_edit_helper.py         # 開窗精修啟動腳本（聚焦模型、顯示目標匯出路徑提示）
│   │
│   ├── unirig/
│   │   └── unirig_worker.py              # 獨立 Python 3.11 venv 內執行之兩階段骨架與蒙皮包裝器
│   │
│   └── godot_sandbox/                    # 專用 Godot 4.7.2 驗證沙盒專案（與正式遊戲專案隔離）
│       ├── project.godot
│       ├── scenes/
│       │   └── lod_inspector.tscn        # 離屏 Forward+ 檢視場景（主燈、三點光、攝影機）
│       ├── scripts/
│       │   └── lod_inspector.gd          # 多距離著色／線框截圖與 RenderingServer 面數遙測
│       └── staging/                      # 暫存待測 .glb（每次驗收前自動清空）
│
├── tests/                                # 單元與整合測試（依模組隔離）
│   ├── conftest.py                       # 測試工作區隔離與假引擎 Fixture
│   ├── test_core_schemas.py
│   ├── test_state_machine.py
│   ├── test_gpu_mutex.py
│   └── test_stage2_mapper.py
│
└── workspaces/                           # 【執行期工作區】不進版控，按 asset_id 嚴格隔離
    └── hero_vampire_knight_20261220_a7f2/
        ├── asset_manifest.json           # 任務唯一真相來源（原子更新）
        ├── logs/
        │   ├── stage1_generate.log
        │   ├── stage2_optimize.log
        │   ├── stage3a_unirig.log
        │   ├── stage3b_normalize.log
        │   └── stage4b_godot_lod.log
        ├── 01_raw/
        │   └── vampire_knight_raw.glb
        ├── 02_baked/
        │   ├── stage2_job.json           # 傳給 stage2_entry.py 的標準化參數檔
        │   ├── vampire_knight_baked.glb
        │   ├── vampire_knight_work.blend
        │   └── metrics_stage2.json       # Gate 1 報告
        ├── 03_rigged/
        │   ├── vampire_knight_rigged_raw.fbx
        │   ├── vampire_knight_rigged.glb
        │   └── rig_report.json           # Gate 2 報告
        └── 04_godot_verify/
            ├── vampire_knight_lod_2m_shaded.png
            ├── vampire_knight_lod_2m_wire.png
            ├── vampire_knight_lod_15m_shaded.png
            ├── vampire_knight_lod_15m_wire.png
            ├── vampire_knight_lod_40m_shaded.png
            ├── vampire_knight_lod_40m_wire.png
            └── lod_report.json           # Gate 3 報告
```

---

## 2. 跨目錄命名與隔離規則

| 區域 | 命名與管理原則 |
| --- | --- |
| **`asset_id` 目錄** | 強制全小寫蛇形 `{category}_{slug}_{yyyymmdd}_{4hex}`，禁止中文、空白與特殊符號 |
| **階段產物後綴** | Stage 1: `{slug}_raw.glb`；Stage 2: `{slug}_baked.glb` / `{slug}_work.blend`；Stage 3: `{slug}_rigged_raw.fbx` / `{slug}_rigged.glb`；Stage 4B: `{slug}_lod_{distance}m_shaded.png` / `_wire.png` |
| **JSON 參數傳遞檔** | 跨引擎呼叫（如 `stage2_job.json`）優先採檔案傳參而非超長 CLI 參數列，避開 Windows 命令列跳脫與長度限制 |
| **外部既有倉儲** | `E:/blender_plugin/lowpoly_remesher/` 維持原地唯讀引用，不複製原始檔進 `wangp_3d_studio/` |
| **正式遊戲專案** | 僅在人工點擊 `publish_asset` 時才將最終 `.glb` 與 `.import` 寫入目標專案，驗證期全程隔離於 `godot_sandbox/` |
| **Godot 保留字對齊** | 後續擴充碰撞體或動畫軌道須相容 Godot glTF 匯入約定（`-colonly`、`-loop`、`-noimp`） |

---

## 3. Stage 2 呼叫鏈與既有 `lowpoly_remesher` 橋接設計

```text
BlenderAdapter.run_retopo_and_bake()
  │  1. 寫出 02_baked/stage2_job.json
  │  2. 透過 SubprocessRunner 執行：
  │     blender.exe --background --python engine_scripts/blender/stage2_entry.py -- --job-json .../stage2_job.json
  ▼
stage2_entry.py (執行於 Blender 4.2.1 Python 環境)
  │  3. 將 lowpoly_remesher_root 插入 sys.path
  │  4. 優先調用既有 retopo_bake_pipeline（或 bpy.ops.hiyi.retopo_and_bake）
  │     ├─ 產出 02_baked/{slug}_baked.glb
  │     └─ 另存保留完整材質節點的 02_baked/{slug}_work.blend（供人工精修接力）
  │  5. 執行記憶體重置，並呼叫 verify_glb_metrics.py 驗證剛產出的 baked.glb
  │  6. 將驗證結果正規化為 Stage2MetricsReport 結構，寫入 02_baked/metrics_stage2.json
  ▼
BlenderAdapter
     7. 讀取 metrics_stage2.json → 以 Pydantic Stage2MetricsReport.model_validate() 驗收 Gate 1
```
