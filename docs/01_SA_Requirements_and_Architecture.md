# WanGP 3D 資產自動化產線外掛 — 系統分析與技術架構（SA）

## 1. 系統邊界與資產分流策略

### 1.1 系統邊界（In-Scope vs. Out-of-Scope）

| 範圍類別 | 明確涵蓋（In-Scope） | 明確排除（Out-of-Scope） |
| --- | --- | --- |
| **模型生成與輸入** | 呼叫 WanGP 3D 生成任務；支援匯入外部 `.glb` / `.obj` 直接進入優化階段 | 2D 概念圖精修、手動高模雕刻（ZBrush / Blender Sculpt） |
| **拓撲與材質處理** | 無頭批次減面、重拓撲、自動展 UV、PBR 三通道烘焙（Albedo / Normal / Roughness）、座標原點與朝向標準化 | 手工拓撲修邊、手繪貼圖（Substance Painter 流程） |
| **骨架與權重綁定** | 整合 UniRig 兩階段自動骨架生成與蒙皮權重預測；提供一鍵開窗交接至 Blender / Auto-Rig Pro 精修並回存 | 於網頁端手刷頂點權重（Weight Painting）、客製化複雜控制骨架（IK/FK Control Rig）與動畫關鍵影格製作 |
| **檢視、驗收與發佈** | 網頁 Three.js 即時互動檢視；背景喚起 Godot 4 執行實機匯入、LOD 降面計算、多距離著色／線框截圖與數據驗收；單鍵發佈至目標專案 | 遊戲內物理腳本、AI 狀態機、角色控制器與場景關卡組裝 |

### 1.2 資產分流策略
系統依據使用者選擇的資產類型自動決定管線路徑：
- **靜態資產線（`prop` / `building`）**：Stage 1（生成／匯入） → Stage 2（重拓撲與烘焙） → Stage 4（Three.js 檢視 ＋ Godot 4 實機 LOD 驗收）。
- **動態角色與生物線（`unit` / `hero` / `creature`）**：Stage 1 → Stage 2 → Stage 3（UniRig 自動綁定與標準化，可選觸發 Blender/ARP 人工精修） → Stage 4。

---

## 2. 功能清單（Functional Requirements）

### FR-01：任務與工作區生命週期管理
| 編號 | 功能名稱 | 核心處理與輸入／輸出 | 驗收基準 | 優先級 |
| --- | --- | --- | --- | --- |
| FR-01.1 | 資產任務建立與隔離 | 依資產類別與名稱建立獨立任務目錄與 `asset_manifest.json` | 每次任務產物完全隔離，不覆寫既有資產 | P0 |
| FR-01.2 | 管線狀態機與斷點續跑 | 紀錄各階段狀態，支援從任意已完成節點重跑後續步驟（例如保留低模只重抽骨架） | 重跑 Stage 3 時不重複觸發 Stage 1 與 Stage 2 | P0 |
| FR-01.3 | 歷史資產清單與載入 | 掃描工作區清單並於介面左側列出歷史資產縮圖、狀態標籤與面數摘要 | 點選歷史項目可立即還原參數與 Three.js 預覽 | P1 |

### FR-02：AI 3D 生成與外部模型匯入（Stage 1）
| 編號 | 功能名稱 | 核心處理與輸入／輸出 | 驗收基準 | 優先級 |
| --- | --- | --- | --- | --- |
| FR-02.1 | WanGP 3D 生成調度 | 接收文字／圖片 Prompt、Seed 與引擎參數，執行生成並輸出原始高模 `.glb` | 成功產出非空 `.glb` 並寫入 Manifest | P0 |
| FR-02.2 | 外部模型旁路匯入 | 允許上傳或指定本機 `.glb` 檔，跳過 Stage 1 直接進入 Stage 2 | 支援外部生成或既有高模沿用同一套優化與驗收管線 | P0 |
| FR-02.3 | 原始高模基礎體檢 | 解析原始檔面數、材質數量與邊界框尺寸作為優化前基準值 | 損毀或無網格檔案於入口階段即攔截並報錯 | P1 |

### FR-03：自動化重拓撲、展 UV 與 PBR 烘焙（Stage 2）
| 編號 | 功能名稱 | 核心處理與輸入／輸出 | 驗收基準 | 優先級 |
| --- | --- | --- | --- | --- |
| FR-03.1 | 資產預算預設集管理 | 提供 `prop`、`unit`、`hero`（及 `building`、`creature`）預算設定，涵蓋目標面數、重拓撲演算法與貼圖解析度 | 切換預設自動帶入對應面數上限與烘焙參數，並允許進階覆寫 | P0 |
| FR-03.2 | 無頭重拓撲與 OPTIX 烘焙 | 呼叫 Blender 4.2.1 LTS 背景執行既有的 `retopo_bake_pipeline.py`（支援 ReQuad / AutoRemesher / QuadriFlow）、展 UV、OPTIX 烘焙三通道貼圖，輸出乾淨低模 `.glb` 與 `.blend` | 產出模型原點精準貼齊底部中心 `(0.0, 0.0, 0.0)`、正面朝 Blender `-Y`、縮放歸一 `(1, 1, 1)` | P0 |
| FR-03.3 | 幾何與貼圖品質閘門 | 自動呼叫 `verify_glb_metrics.py` 驗證最終面數、UV 完整度與貼圖內容 | 回傳 JSON 報告確認三角面數達標且 Albedo / Normal / Roughness 均通過非全黑檢查 | P0 |

### FR-04：開源 AI 骨架與權重綁定（Stage 3 — UniRig）
| 編號 | 功能名稱 | 核心處理與輸入／輸出 | 驗收基準 | 優先級 |
| --- | --- | --- | --- | --- |
| FR-04.1 | UniRig 兩階段自動綁定 | 接收 Stage 2 乾淨低模 `.glb`，依序呼叫 UniRig 進行骨架預測（Skeleton Prediction）、頂點權重預測（Skinning Prediction）並合併網格與骨架 | 支援人形、四足動物與奇幻生物；輸出具備完整關節層級與蒙皮權重的模型 | P0 |
| FR-04.2 | 骨架隨機種子重抽與篩選 | 介面提供 Seed 調整與重抽按鈕，可針對不滿意的關節拓撲重新推論 | 僅重跑骨架推論與合併，不影響 Stage 2 烘焙貼圖 | P1 |
| FR-04.3 | Godot 友善格式標準化 | 透過 Blender 無頭後處理腳本讀入 UniRig 產出，驗證 Y-up 座標、套用變換、保留 PBR 貼圖封裝，統一輸出純變形骨骼 `.glb` | 匯入 Godot 4 時 `Skeleton3D` 層級無負縮放、無額外雜質節點且材質無遺失 | P0 |
| FR-04.4 | Blender / ARP 精修接力 | 提供「開啟 Blender 精修」按鈕，以 GUI 視窗載入工作檔讓使用者微調權重或改用 Auto-Rig Pro 重綁，並提供「重新掃描匯出檔」同步回管線 | 手動覆寫後自動觸發指標驗證並更新至 Three.js 預覽 | P1 |

### FR-05：網頁即時 3D 互動檢視器（Stage 4A — Three.js）
| 編號 | 功能名稱 | 核心處理與輸入／輸出 | 驗收基準 | 優先級 |
| --- | --- | --- | --- | --- |
| FR-05.1 | 多階段模型零延遲對比 | 內嵌 Three.js 畫布，支援於 原始高模 / 烘焙低模 / 最終綁定版 間一鍵切換檢視 | 切換版本時保留當前鏡頭視角以便比對輪廓與細節損失 | P0 |
| FR-05.2 | 著色、線框與 PBR 通道檢視 | 提供 PBR 預設著色、線框疊加（Wireframe）、單獨檢視 Base Color / Normal / Roughness 與旋轉環境光 | 可於網頁端即時辨識法線破面、接縫與拓撲流向 | P0 |
| FR-05.3 | 互動骨架測試工具 | 載入含骨架 `.glb` 時啟用 `SkeletonHelper` 透視顯示骨骼，點選任一關節可透過滑桿旋轉 X/Y/Z 軸測試蒙皮變形 | 免開 Blender 即可於 10 秒內確認關節是否拉扯或權重異常 | P1 |
| FR-05.4 | 資產幾何 HUD 面板 | 即時顯示頂點數、三角面數、骨骼數、實際公尺邊界框（寬×高×深）與貼圖解析度 | 數據與後端 `verify_glb_metrics.py` 檢核結果一致 | P0 |

### FR-06：Godot 4 實機 LOD 驗收與發佈（Stage 4B）
| 編號 | 功能名稱 | 核心處理與輸入／輸出 | 驗收基準 | 優先級 |
| --- | --- | --- | --- | --- |
| FR-06.1 | Godot 4 原生匯入與 LOD 建置 | 將最終 `.glb` 複製至專用驗證沙盒專案，執行 Godot 4.7.2 `--headless --import` 觸發內建 meshoptimizer 生成自動 LOD 與合併陰影網格 | 匯入日誌驗證通過 `0 FAIL / 0 Leaks` | P0 |
| FR-06.2 | 多距離實機雙圖渲染驗收 | 喚起專用 Godot 4 檢視場景，依設定距離（預設 2m / 15m / 40m）與 `mesh_lod_threshold`（預設 1.0），輸出各距離「PBR 著色圖」與「線框圖」共 6 張截圖 | 畫面呈現真實 Forward+ 光影與各距離肉眼可見的 LOD 網格簡化狀態 | P0 |
| FR-06.3 | 實機 LOD 效能遙測表 | 同步回傳各測試距離實際送進 GPU 繪製的三角面數、LOD 降面百分比與材質綁定清單 | 介面以對照表清晰展示距離遞增時的面數遞減曲線 | P0 |
| FR-06.4 | 單鍵發佈至正式遊戲專案 | 驗收通過後，將 `.glb` 與標準化 `.import` 設定寫入目標 Godot 專案資產資料夾（例如 `D:\game_center\wc4`），更新狀態為 `PUBLISHED` | 目標專案開啟即可直接使用，無需再次手動調整匯入參數 | P1 |

### FR-07：系統資源排程與容錯控管
| 編號 | 功能名稱 | 核心處理與輸入／輸出 | 驗收基準 | 優先級 |
| --- | --- | --- | --- | --- |
| FR-07.1 | GPU VRAM 互斥排隊鎖 | 管控所有耗用 GPU 任務嚴格序列執行，透過子程序隔離結束自動釋放顯存 | 16GB VRAM 環境下連續跑完 4 階段零 OOM 崩潰 | P0 |
| FR-07.2 | 即時日誌串流與逾時中止 | 串流各子程序 stdout/stderr 至介面終端區塊，並提供任務取消與逾時強制終止機制 | 單一引擎卡死不拖垮 WanGP 主伺服器 | P0 |

---

## 3. 四層解耦技術架構

| 架構層級 | 核心元件 | 技術棧 | 職責與邊界說明 |
| --- | --- | --- | --- |
| **L1：表現層（UI Layer）** | WanGP 外掛分頁、Three.js 3D 檢視器、Godot LOD 畫廊 | Gradio / Web Components、Three.js (ES Module)、HTML5 Canvas | 參數輸入、任務狀態展示、3D 互動檢視、骨架試轉與 Godot 實機截圖比對；不接觸任何本機子程序邏輯 |
| **L2：協調與狀態層（Orchestration Layer）** | Pipeline Controller、Job Queue、GPU Mutex、Manifest Store | Python 3.10+（WanGP 主環境）、Pydantic | 維護任務狀態機、排隊與 GPU 獨佔鎖、驗證輸入輸出契約、純路徑交接（Path-based Handoff） |
| **L3：引擎轉接層（Worker Adapters）** | WanGPAdapter、BlenderAdapter、UniRigAdapter、GodotAdapter | 獨立子程序（subprocess）＋ 各引擎專屬執行環境 | 將標準化 JSON 指令轉譯為各外部引擎的 CLI 命令，解析退出碼與輸出 JSON，隔離環境依賴 |
| **L4：儲存與資產契約層（Storage Layer）** | Workspace 目錄樹、`asset_manifest.json`、預設組態檔 | 本機檔案系統（JSON + GLB + BLEND + PNG） | 保存各階段不可變產物、檢核報告與截圖，提供斷點續跑與歷史追溯依據 |

### Stage 3 開源自動綁定引擎（UniRig）技術摘要
- 採用清華大學與 Tripo 開源的 **UniRig（MIT 授權）**，8GB+ CUDA VRAM 即可完成跨物種自動綁定。
- **階段 (a) 骨架拓撲預測（Skeleton Tree GPT）**：Shape Encoder 取樣 Stage 2 低模點雲與法線，自回歸 Transformer 輸出具父子階層的骨架樹。
- **階段 (b) 蒙皮權重預測（Bone-Point Cross Attention）**：融合點雲與骨架特徵，透過 Weight Decoder 產出頂點蒙皮權重並合併輸出。
- **後處理與演進預留**：輸出純變形骨骼後經 Blender 無頭腳本補齊/確認 PBR 貼圖與座標標準化；`IRiggerAdapter` 介面亦預留未來切換至 **SkinTokens**（14GB+ VRAM）。

---

## 4. 端對端資料流、品質閘門與狀態機

| 階段 | 執行引擎 | 主要輸入檔案 | 主要輸出產物 | 品質閘門（Quality Gate） |
| --- | --- | --- | --- | --- |
| **Stage 1** | WanGP / 匯入器 | Prompt / 參考圖 / 外部檔 | `raw_highpoly.glb` | **Gate 0**：檔案存在、非零位元組、具合法 glTF 網格結構 |
| **Stage 2** | Blender 4.2.1 LTS (OPTIX) | `raw_highpoly.glb` ＋ 預設參數 | `lowpoly_baked.glb`、`work.blend`、`metrics_stage2.json` | **Gate 1**：面數 ≤ 預算上限、原點貼地 `(0,0,0)`、Albedo/Normal/Roughness 皆非全黑 |
| **Stage 3** | UniRig (CUDA) ＋ Blender 標準化 | `lowpoly_baked.glb` ＋ seed | `rigged_raw.fbx`、`rigged_final.glb`、`rig_report.json` | **Gate 2**：至少 1 根 Root 骨骼、無孤立環狀骨骼、頂點權重總和歸一、材質未遺失 |
| **Stage 4A** | Three.js（瀏覽器） | 任一階段 `.glb` | 互動畫面與關節測試 | 人工視覺快速檢核（線框、UV、關節拉扯） |
| **Stage 4B** | Godot 4.7.2 | 靜態取 `lowpoly_baked.glb`；動態取 `rigged_final.glb` | 6 張實機截圖（3 距離 × 著色／線框）、`lod_report.json` | **Gate 3**：匯入 0 FAIL / 0 Leaks、遠距離面數確實隨 LOD 遞減、無破面與貼圖遺漏 |

### 任務有限狀態機（Job FSM）
- **正常流轉**：`CREATED` → `GENERATING` → `GENERATED` → `OPTIMIZING` → `OPTIMIZED` →（若啟用骨架：`RIGGING` → `RIGGED`）→ `VERIFYING_LOD` → `VERIFIED` → `PUBLISHED`。
- **異常與人工介入**：任一執行中狀態失敗轉入 `FAILED`（保留 `last_valid_status` 供斷點續跑）；手動精修時標記 `MANUAL_EDITING`，回存重檢通過 Gate 2 後恢復為 `RIGGED`。

---

## 5. 非功能性需求與技術風險緩解

1. **16GB VRAM 絕對互斥**：所有 GPU 任務透過全域 `GPU_LOCK` 排隊，子程序執行完即退出，由 OS 100% 回收 VRAM。
2. **Python 依賴完全隔離**：UniRig 使用獨立 Python 3.11 + PyTorch CUDA 虛擬環境，不與 WanGP 或 Blender Python 混裝。
3. **逾時保護**：Stage 2 預設 300 秒、Stage 3 預設 240 秒、Stage 4B 預設 120 秒。

| 潛在風險 | 影響 | 緩解與防禦設計 |
| --- | --- | --- |
| **UniRig 輸出遺失 PBR 貼圖或座標軸偏轉** | 高 | 後處理強制經 Blender 無頭腳本將 Stage 2 烘焙好的 PBR 材質重新對接／確認打包，強制 `+Y Up` 與套用變換再輸出 `.glb` |
| **複雜服裝／盔甲自動蒙皮權重拉扯** | 中 | Three.js 提供關節試轉快速曝險，並提供 FR-04.4 一鍵開窗接力 Blender / Auto-Rig Pro 精修權重，回存後無縫續跑 |
| **Godot 4 匯入快取殘留導致驗收誤判** | 中 | 每次驗收前清空沙盒暫存與 `.godot/imported` 快取，確保全新匯入結果 |
| **近景角色受自動 LOD 影響臉部／關節** | 中 | 檢視器允許調整 `mesh_lod_threshold`（含設為 0.0 停用 LOD），核准後同步寫入目標專案 `.import` 參數 |
