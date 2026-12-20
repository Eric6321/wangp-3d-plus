# Phase 7A 唯讀技術探測報告：Pinokio Wan2GP 自動更新機制與零侵入外掛介面

- **執行日期**：2026-12-20
- **目標主程式目錄（100% 唯讀）**：`D:\pinokio\api\wan.git`
- **本專案目錄**：`D:\wangp-3d-plus`
- **永久工程紅線補錄**：已於 `D:\wangp-3d-plus\AGENTS.md`（目前 35 行 ≤ 90 行）新增第 7 條「外部主程式自動更新零侵入（永久禁令）」。
- **兩個外部倉儲零污染驗證**：`D:\pinokio\api\wan.git` 與 `D:\pinokio\api\wan.git\app` 的 `git status --short` 與探測前完全一致，零新增、零修改、零刪除。
- **Phase 7A 狀態**：**`PASS`**（尚未 commit，待人工確認後規劃 Phase 7B 零侵入實作）

---

## 1. Pinokio 與 Wan2GP 自動更新機制及 `.gitignore` 邊界分析

### 1.1 雙層 Git 倉儲結構
- **外層倉儲**：`D:\pinokio\api\wan.git`（具 `.git`，無 `.gitignore`；包含 Pinokio 生命週期腳本 `update.js`、`start.js`、`install.js`、`pinokio.js`，其下 `app/` 為未追蹤的獨立內層倉儲）。
- **內層倉儲**：`D:\pinokio\api\wan.git\app`（具 `.git` 與 `.gitignore`，上游為 `https://github.com/deepbeepmeep/Wan2GP`）。

### 1.2 `update.js`（69 行）實際執行指令剖析
依據 `D:\pinokio\api\wan.git\update.js` 原文，點擊 Pinokio Update 時依序執行：
1. NVIDIA 驅動版本檢核（CUDA 13 需 R580+）。
2. 外層 `D:\pinokio\api\wan.git` 執行 `git pull`（無 `git reset`、無 `git clean`）。
3. 內層 `D:\pinokio\api\wan.git\app` 執行 `git pull`（無 `git reset`、無 `git clean`）。
4. 若存在舊目錄 `app/env`，執行 `fs.rm("app/env")`（注意：正式虛擬環境為 `app/venv`）。
5. 執行 `torch.js`（維持 Python 3.11 + `app/venv` + PyTorch CUDA + xformers）。
6. 於 `app/venv` 執行：
   - `uv pip install kaldifst==1.9.0`
   - `uv pip install -r requirements.txt --index-strategy unsafe-best-match`
   - `uv pip install comtypes`

### 1.3 `start.js`（35 行）實際啟動指令
- 使用 `venv: "venv"`、`path: "app"`，自動分配 `SERVER_PORT`，執行：
  `python wgp.py --multiple-images --advanced --mcp-webui --mcp-host 0.0.0.0 --mcp-port 8000 --mcp-allow-read-file-system`

### 1.4 100% 零影響自動更新的安全掛載落點結論
- 實測 `D:\pinokio\api\wan.git\app\.gitignore` 第 56–60 行明確包含：
  ```gitignore
  wgp_config.json
  plugins_local.json
  /plugins/wan2gp-*/
  !/plugins/wan2gp-ming-image/
  /plugins/wangp-*/
  ```
- 實機執行 `git -C D:/pinokio/api/wan.git/app check-ignore -v plugins/wangp-3d-plus/plugin.py` 命中：
  **`.gitignore:60:/plugins/wangp-*/`**（`rc=0`）。
- **結論**：
  - 將薄殼外掛（僅含 `plugin_info.json` 與將 `D:\wangp-3d-plus` 加入 `sys.path` 的薄 `plugin.py`）放置於 **`D:\pinokio\api\wan.git\app\plugins\wangp-3d-plus\`**（或直接建立目錄連結），並透過 Wan2GP 內建 Plugin Manager 啟用（寫入已被 `.gitignore:56` 忽略的 `wgp_config.json`）：
    1. **不會**污染外層 `wan.git` 或內層 `app/` 的 `git status`。
    2. **不會**在 `update.js` 執行 `git pull` 時造成任何合併衝突。
    3. **不會**在 `update.js` 更新時被清除（`update.js` 不執行 `git clean` 也不碰 `/plugins/wangp-*/`）。
    4. **不需要**修改 `wgp.py`、`requirements.txt`、`start.js`、`update.js` 或任何 Git 追蹤檔。

---

## 2. Wan2GP 虛擬環境與零衝突依賴評估

- **偵測到的虛擬環境 Python**：`D:\pinokio\api\wan.git\app\venv\Scripts\python.exe`
- **實測版本清單**：

| 套件 | Wan2GP `app/venv` 實測版本 | `wangp-3d-plus` 需求 | 相容性結論 |
| --- | --- | --- | --- |
| Python | `3.11.14` | `>=3.10` | 完全相容 |
| `gradio` | `5.29.0` | `>=4.0` | 完全相容（注意：主程式為 Gradio 5.29，非 6.x） |
| `fastapi` | `0.141.1` | `>=0.110` | 完全相容 |
| `uvicorn` | `0.52.4` | `>=0.29` | 完全相容 |
| `pydantic` | `2.11.10` | `>=2.0,<3.0` | 完全相容 |
| `pyyaml` | `6.0.3` | `>=6.0` | 完全相容 |
| `pygltflib` | `1.16.5` | `>=1.16` | **已內建！零缺件** |
| `httpx` | `0.28.1` | `>=0.27` | 完全相容 |
| `torch` | `2.10.0+cu130` | — | CUDA 可用（`NVIDIA GeForce RTX 5080`） |

- **零衝突依賴載入策略**：
  - `wangp-3d-plus` 全部核心與 UI 依賴在 `app/venv` 皆**已預裝且版本完全相容**，**完全不需對 `app/venv` 執行任何 `pip install`**，也完全不會在 `update.js` 重跑 `uv pip install -r requirements.txt` 後失效。
  - 外掛薄殼僅需在載入時以 `sys.path` 指向 `D:\wangp-3d-plus`（透過環境變數或設定檔解析，不硬寫死也支援本機預設），即可零安裝、零污染匯入 `plugin_app`。

---

## 3. `WAN2GPPlugin` 真實 API、原生 Web App 掛載、VRAM 鎖與 3D 生成現況

### 3.1 `PluginManager` 載入機制（`shared/utils/plugins.py:1779-1840`）
- `discover_plugins()` 掃描 `app/plugins/` 下包含 `plugin.py` 或 `__init__.py` 的子目錄。
- `load_plugins_from_directory()` 對已啟用外掛執行 `importlib.import_module(f"{plugin_dir_name}.plugin")`，尋找第一個 `issubclass(obj, WAN2GPPlugin) and obj != WAN2GPPlugin` 的類別，以**無參數 `obj()`** 實例化後套用 `plugin_info.json` 並呼叫 `plugin.setup_ui()`。

### 3.2 原生 FastAPI / ASGI 掛載鉤子（**無須修改 `wgp.py`，也無須額外開 Sidecar Port**）
- `shared/utils/plugins.py:550` 原生提供：
  ```python
  def register_web_app(self, path: str, factory: callable) -> None
  ```
  - 規則：`path` 須匹配 `^/[a-z][a-z0-9_-]*$` 且不可與保留路徑衝突（如 `/studio` 合法，不在 `_RESERVED_WEB_APP_PATHS` 中！）。
  - `factory()` 回傳一個 `FastAPI`（或任意 ASGI）實例，由 Wan2GP 主伺服器啟動時**同源掛載於 `/studio`** 並自動受其驗證保護。
  - 官方實作範本見 `app/plugins/avatar/plugin.py:52,70-76`（註冊 `self.register_web_app("/avatar", self.create_web_app)`，並於 Gradio Tab 用 `<iframe data-src="./avatar/...">` 嵌入）。
  - **結論**：Phase 7B 可直接呼叫 `self.register_web_app("/studio_3d", self.create_web_app)`（避免與未來保留路徑撞名，由該 FastAPI sub-app 提供 `/studio/jobs*`、`/studio/assets/*`、`/studio/static/*`），完全同源、零修改 `wgp.py`、不需自起獨立 Sidecar 執行緒！

### 3.3 官方 GPU / VRAM 互斥與釋放機制（`shared/utils/process_locks.py`）
- Wan2GP 不使用我們原先臆測的 `unload_model` / `free_vram` global，而是透過官方模組 `shared.utils.process_locks`（見 `app/plugins/sample/plugin.py:11,21-29` 與 `shared/utils/process_locks.py:157-257`）：
  - `acquire_GPU_ressources(state, process_id, process_name, gr=gr)`：協調主生成流程暫停／卸載 VRAM，並觸發所有已註冊 resident 的 `release_vram_callback()` + `torch.cuda.synchronize()`。
  - `release_GPU_ressources(state, process_id)`：歸還 GPU 控制權給主程式。
  - `any_GPU_process_running(state, process_id)`：檢查是否有其他外掛或主生成正佔用 GPU。
  - 取得 `state` 的官方方式：在 `setup_ui()` 呼叫 `self.request_component("state")`，Wan2GP 注入為 `self.state`。

### 3.4 原生 3D 模型生成能力現況（`app/models/`）
- 此版 Wan2GP **已原生內建多款 3D `.glb` 生成模型**，包括：
  - `models/hunyuan3d/hunyuan3d_handler.py`：`hunyuan3d_21_shape`（Shape 生成）與 `hunyuan3d_21_paint`（PBR 貼圖繪製），支援 `.glb/.obj/.ply/.stl`。
  - `models/hi3d/hi3d_handler.py`、`models/recon3d/recon3d_handler.py`、`models/glb_coder/glb_coder_handler.py`、`models/animate_any_mesh/animate_any_mesh_handler.py`。
- 外掛呼叫方式（見 `app/plugins/sample/plugin.py:92,115`）：`add_tab` 的 `component_constructor` 可接收 `api_session`（`def create_ui(self, api_session):`），透過 `api_session.submit_task(settings_dict, callbacks=...)` 提交生成任務並取得 `result.generated_files[0]`！

### 3.5 現有 `D:\wangp-3d-plus\plugin.py` 與 `plugin_info.json` 逐項差異對照表

| 項目 | Wan2GP 真實規格（實機證據） | 現有 `D:\wangp-3d-plus` 實作 | Phase 7B 調整建議 |
| --- | --- | --- | --- |
| `plugin_info.json` 欄位 | `name`, `author`, `version`, `description`, `date`, `wan2gp_version`, `info_card`（見 `plugins/sample/plugin_info.json`） | `name`, `id`, `version`, `entry_point`, `plugin_class`, `description`, `requires_gradio` | 補齊 `author`, `date`, `wan2gp_version`, `info_card` 同時保留既有欄位維持相容 |
| `WAN2GPPlugin` 匯入 | `from shared.utils.plugins import WAN2GPPlugin`（完全吻合！） | 已吻合，含 `_StandalonePluginBase` 降級 | 保留，並補上 `register_web_app` 與 `request_component` 降級方法 |
| `request_global` 行為 | `request_global(name)` 為**無回傳值註冊**，由主程式注入為 `self.<name>` 屬性（`plugins.py:502`） | 誤當作 getter 呼叫 `hook = self.request_global(...)` | 修正為於 `setup_ui()` 註冊 `request_component("state")`，並對接 `shared.utils.process_locks` |
| FastAPI 路由掛載 | 官方 `self.register_web_app(path, factory)`（`plugins.py:550`），`factory()` 回傳獨立 FastAPI App | 自訂 `mount_routes(fastapi_app)`（主程式不會自動呼叫） | 改用官方 `register_web_app("/studio_3d", self.create_web_app)`，並讓 `viewer.html` 與 `wangp_tab.py` 支援掛載前綴 `/studio_3d` |
| `component_constructor` | 可無參或收 `api_session`（`create_ui(self, api_session=None)`） | `lambda: build_studio_tab(self.controller)` | 接受可選 `api_session`，後續可接線 `hunyuan3d_21_shape` 原生 3D 生成 |
| Gradio 版本差異 | 主程式為 `gradio 5.29.0`（本機獨立測試為 `gradio 6.34.0`） | 已使用標準 `gr.Row/Column/Accordion/Gallery/Dataframe/HTML` | Phase 7B 須於 `app/venv`（Gradio 5.29）實機驗證 `build_studio_tab()` 無參數相容性差異 |

---

## 4. 強制實機探測原文輸出

### 探測 1：Git 邊界、更新腳本與外掛目錄結構

**實際執行指令**：
```powershell
python -c "..." # 依任務指令探測 1
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
ROOT EXISTS: True
=== CHECK: D:\pinokio\api\wan.git ===
  .git exists: True
  .gitignore exists: False
  git status: M start.js
?? .vscode/
?? app/
?? wangp-api-service/
  check-ignore plugins/wangp-3d-plus/plugin.py (rc=1): (NOT_IGNORED)
=== CHECK: D:\pinokio\api\wan.git\app ===
  .git exists: True
  .gitignore exists: True
  git status: ?? icons/lora_previews/
?? loras_metadata/
?? patch_triton_fp16.py
?? ~env/
  check-ignore plugins/wangp-3d-plus/plugin.py (rc=0): .gitignore:60:/plugins/wangp-*/	plugins/wangp-3d-plus/plugin.py
PINOKIO_SCRIPT: update.js EXISTS
PINOKIO_SCRIPT: start.js EXISTS
PINOKIO_SCRIPT: install.js EXISTS
PINOKIO_SCRIPT: pinokio.js EXISTS
=== app/plugins/ ===
  PLUG DIR  about
  PLUG DIR  avatar
  PLUG DIR  configuration
  PLUG DIR  downloads
  PLUG DIR  guides
  PLUG DIR  media_flow
  PLUG DIR  models_manager
  PLUG DIR  motion_designer
  PLUG DIR  plugin_manager
  PLUG DIR  sample
  PLUG DIR  showrunner
  PLUG DIR  video_mask_creator
  PLUG DIR  wan2gp-about
  PLUG DIR  wan2gp-configuration
  PLUG DIR  wan2gp-cover-studio
  PLUG DIR  wan2gp-downloads
  PLUG DIR  wan2gp-gallery
  PLUG DIR  wan2gp-guides
  PLUG DIR  wan2gp-lora-manager
  PLUG DIR  wan2gp-lora-multipliers-ui
  PLUG DIR  wan2gp-motion-designer
  PLUG DIR  wan2gp-plugin-manager
  PLUG DIR  wan2gp-sample
  PLUG DIR  wan2gp-video-mask-creator
```

---

### 探測 2：定位 Wan2GP 虛擬環境 Python 與套件版本

**實際執行指令**：
```powershell
$py = "D:\pinokio\api\wan.git\app\venv\Scripts\python.exe"
& $py -c "..." # 查詢 Python、gradio、fastapi、uvicorn、pydantic、pyyaml、pygltflib、httpx、torch 與 CUDA
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
DETECTED_WAN_PYTHON: D:\pinokio\api\wan.git\app\venv\Scripts\python.exe
Python: 3.11.14 (main, Oct 14 2025, 21:21:22) [MSC v.1944 64 bit (AMD64)]
gradio: 5.29.0
fastapi: 0.141.1
uvicorn: 0.52.4
pydantic: 2.11.10
pyyaml: 6.0.3
pygltflib: 1.16.5
httpx: 0.28.1
torch: 2.10.0+cu130
CUDA available: True device: NVIDIA GeForce RTX 5080
```

---

### 探測 3：驗證 `AGENTS.md` 行數與兩個倉儲零污染檢查

**實際執行指令**：
```powershell
python -c "from pathlib import Path; lines = len(Path('AGENTS.md').read_text(encoding='utf-8').splitlines()); assert lines <= 90, f'AGENTS.md exceeds 90 lines: {lines}'; print(f'OK AGENTS.md ({lines} lines)')"
git status --short
git -C "D:/pinokio/api/wan.git" status --short
git -C "D:/pinokio/api/wan.git/app" status --short
```

**退出碼**：`0`

**stdout/stderr 原文**：
```text
OK AGENTS.md (35 lines)
--- wangp-3d-plus git status ---
 M AGENTS.md
--- wan.git git status ---
 M start.js
?? .vscode/
?? app/
?? wangp-api-service/
--- wan.git/app git status ---
?? icons/lora_previews/
?? loras_metadata/
?? patch_triton_fp16.py
?? ~env/
```
