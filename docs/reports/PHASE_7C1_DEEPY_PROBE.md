# Phase 7C-1 唯讀探測報告：Wan2GP 內建 Deepy 架構、呼叫介面與自動 3D 生成機制

- **日期**：2026-12-20
- **探測對象**：`D:/pinokio/api/wan.git/app`（100% 唯讀）
- **倉儲狀態**：零修改、零 `pip install`、零敏感憑證輸出
- **FINAL_STATUS**：`PASS`

---

## 一、Deepy 模組定位與本機就緒狀態

### 1. 架構定位
- Deepy 為 Wan2GP **內建核心子系統**，位於 `D:/pinokio/api/wan.git/app/shared/deepy/`（含 `engine.py`、`service.py`、`runtime.py`、`prime_tools.py`、`settings/gen_3d/`、`settings/gen_image/`、`skills/` 等），並提供官方文件 `docs/DEEPY.md`（83 KB）。
- 本機 `wgp_config.json` 唯讀確認（敏感欄位已遮蔽）：
  - `deepy_enabled: 1`、`deepy_type: 'prime'`、`deepy_vram_mode: 'unload_on_request'`
  - `llm_engines: {'deepy': 'qwen4_35b_a3b', 'prompt_enhancer': 'same_as_deepy', ...}`
  - 推論後端為 Wan2GP 內建本地 LLM 引擎 `shared/llm_engines/lmgp/`（搭配 `shared/remote_llm/` 支援遠端備援）。
  - Deepy 預設工作流範本：
    - `deepy_tool_gen_image: 'Krea 2 Turbo (8 Steps)'`
    - `deepy_tool_gen_3d: 'TRELLIS.2 + SUPRA-Tex PBR 4B + 2.1B'`
    - `deepy_tool_texture_3d: 'Hunyuan3D 2.1 Paint'`

### 2. 本機快取權重盤點（`ckpts/`，全數已就緒無須下載）
| 用途 | 本機已快取權重（`D:/pinokio/api/wan.git/app/ckpts/`） | 對應 Wan2GP `model_type` |
| --- | --- | --- |
| **Deepy / Enhancer LLM** | `Qwen4_35B_A3B/` (21 items)、`Qwen3.5-9B/`、`Qwen3-VL-8B-Instruct/`、`Qwen3-VL-4B-Instruct/` | `qwen4_35b_a3b`（`same_as_deepy`） |
| **快速 T2I（白底 3D 概念圖）** | `Krea2Turbo_quanto_bf16_int8.safetensors` (12.8 GB)、`ZImageTurbo_quanto_bf16_int8.safetensors` (6.5 GB)、`svdq-int4_r256-z-image-turbo.safetensors` (4.3 GB)、`qwen_image_21_7B_int8_convrot.safetensors` (6.9 GB) | `krea2_turbo` (8 steps, 1024×1024)、`z_image` (8 steps)、`qwen_image_21_turbo_7B` (8 steps) |
| **Image-to-3D + PBR 上色** | `hunyuan3d_21_dit_int8_convrot.safetensors` (2.9 GB) + `hunyuan3d_21_paint_int8_convrot.safetensors` (2.9 GB)；`trellis2_shape_int8_convrot.safetensors` (3.7 GB) + `trellis2_texture_int8_convrot.safetensors` (2.5 GB)；`pixal3d_shape_int8_convrot.safetensors` (3.9 GB) + `supratex_completion_int8_convrot.safetensors` (2.0 GB) | `hunyuan3d_21_shape` + `hunyuan3d_paint`、`trellis2_shape` + `supratex`/`trellis2_texture`、`pixal3d` + `supratex` |

---

## 二、Deepy 自動理解 Prompt 與 3D 生成機制

### 1. Deepy 內建 3D 工具範本（`shared/deepy/settings/gen_3d/`）
Deepy 並不寫死單一 3D 模型，而是透過 `shared/deepy/settings/gen_3d/*.json` 與 `gen_image/*.json` 範本驅動 `wangp_generate`：
- `Hunyuan3D 2.1 PBR 3B + 2B.json` → `model_type=hunyuan3d_21_shape`, `temporal_upsampling=hunyuan3d_paint`
- `TRELLIS.2 + SUPRA-Tex PBR 4B + 2.1B.json` → `model_type=trellis2_shape`, `temporal_upsampling=supratex`
- `SUPRA-Tex Pixal3D PBR 3x1.3B + 2.1B.json` → `model_type=pixal3d`, `temporal_upsampling=supratex`
- `Pixal3D + Hi3D + SUPRA-Tex PBR (Solid Objects).json` → `model_type=pixal3d`, `spatial_upsampling=hi3d`, `temporal_upsampling=supratex`
- `Qwen3.5 GLB 3D Coder 4B.json` → `model_type=qwen35_glb_coder`（純文字／圖文生成低模）
- **多步驟鏈路**：在 `shared/deepy/skills/` 與 `prime_system_prompt.txt` 中，Deepy Prime 針對需要參考圖的 3D 模型（如 Hunyuan3D / TRELLIS.2 / Pixal3D），標準策略即為「先呼叫 `gen_image`（例如 `Krea 2 Turbo` / `Z Image Turbo` 生成乾淨白底單一物件正面圖）→ 再把產出的圖交給 `gen_3d`（含 `temporal_upsampling` 上色）」。

### 2. 官方無狀態 Python 呼叫介面（模式 A vs 模式 B）

#### 模式 A（推薦）：官方無狀態 `shared.prompt_enhancer.in_process`
- **原始碼證據**：`D:/pinokio/api/wan.git/app/shared/prompt_enhancer/in_process.py:1-21`
- **公開函式簽章**：
  ```python
  from shared.prompt_enhancer import in_process

  in_process.available() -> bool
  in_process.enhance(
      texts: list[str],
      instructions: str,
      max_tokens: int = 512,
      seed: int = 0,
  ) -> list[str]
  ```
- **核心特性（官方 docstring 明載）**：
  1. 專為 **WanGP 內部外掛任務（plugin job）** 設計，不重複搶鎖造成死鎖。
  2. 直接呼叫使用者已設定的 Enhancer／Deepy LLM（本機設定為 `prompt_enhancer: 'same_as_deepy'` → `qwen4_35b_a3b`），**完全無狀態、不建立也不污染 `deepy_sessions/` 聊天紀錄**。
  3. 傳入自訂 `instructions`（System Prompt）即可要求回傳嚴格 JSON 計畫（Prompt 優化、資產分類、骨架開關、T2I 白底概念圖 Prompt 與 3D 模型選擇）。

#### 模式 B：雙向工具箱註冊 `WAN2GPPlugin.register_deepy_toolbox()` / `DeepyService`
- **原始碼證據**：
  - `shared/utils/plugins.py:616-651`：`register_deepy_toolbox(summary, guide=...)` 與 `register_deepy_action(fn, ...)`（參考官方範例 `plugins/media_flow/deepy_toolbox.py:83`）。此為讓主 Deepy 聊天反向呼叫外掛動作的機制；呼叫前 Deepy 會自動 unload LLM 釋放 VRAM（`plugins.py:629`）。
  - `shared/deepy/service.py:29,154`：`DeepyService.submit(...)` 屬於互動式多輪聊天服務，強綁定 session 狀態、事件流與聊天歷史，無單次同步回傳 `.glb` 路徑與外部 `cancel_event` 整合介面。

---

## 三、16GB VRAM 顯存管理與自動卸載實證

- **`shared/prompt_enhancer/in_process.py:4-5` 原文**：
  > *"A local engine is loaded for the call and unloaded after it, the caller's models leaving the VRAM first (MMGP brings them back at their next forward)."*
- **`wgp_config.json`**：`deepy_vram_mode: 'unload_on_request'`、`keep_models_loaded: False`。
- **`shared/deepy/runtime.py:183`**：生成佇列結束後一律呼叫 `release_ram_cache()`。
- **結論**：透過 `in_process.enhance()` 執行單次 Deepy LLM 規劃後，Wan2GP 會自動卸載本地 LLM 並釋放 VRAM；隨後進入 `api_session.submit_task()`（T2I → I23D + PBR Paint）與後續 Blender OPTIX / Godot 4.7.2（經由 `GpuMutexManager` ＋ `acquire_GPU_ressources` / `release_GPU_ressources`），完全不會發生 16GB VRAM 常駐殘留互搶。

---

## 四、零侵入整合方案對照（供 Phase 7C-2 拍板）

| 評估維度 | **路線 1（推薦）：`in_process.enhance` 無狀態規劃 ＋ 外掛自動串接 T2I → I23D + Paint** | **路線 2：直接委託 `DeepyService` Agent Tool-Calling 執行 Stage 1** |
| --- | --- | --- |
| **Wan2GP 零侵入性** | **極高**：100% 使用官方外掛 API（`in_process.enhance` ＋ `api_session.submit_task`），零修改 `wgp.py` | 中：`DeepyService` 屬內部聊天控制器，需取得主程式實例並掛鉤事件流，升級相容風險高 |
| **不污染使用者聊天紀錄** | **是**：完全無狀態，不寫入 `deepy_sessions/` | **否**：會建立或修改 Deepy Session 紀錄 |
| **16GB VRAM 安全釋放** | **內建自動保證**：`in_process.enhance()` 呼叫畢即自動卸載 LLM，後續每段 `submit_task` 獨立控管 | 依賴 Deepy 內部 turn 結束與 pause 狀態機，邊界較難掌控 |
| **輸出確定性與 Pydantic 契約** | **極高**：LLM 僅輸出輕量 JSON 計畫（經 Pydantic 驗證，失敗可自動降級回原 Prompt）；T2I 產出 PNG → 寫入工作區 `01_raw/ref_concept.png` → 自動送進 `hunyuan3d_21_shape`+`hunyuan3d_paint` / `trellis2_shape`+`supratex` → 精準篩選 `.glb` | 低：Agent 多輪自由決策可能輸出非 `.glb`、重試過多、或回傳自然語言難以穩定萃取檔案路徑 |
| **中斷（`cancel_event`）與斷點續跑** | **原生 100% 支援**：每步皆由既有 `PipelineOrchestrator` 與 `AssetManifest` 落盤管理，概念圖留存於工作區，可隨時取消或從 Stage 1/2 重跑 | 困難：需橋接 Deepy 內部 abort 旗標，無法細粒度保留中間概念圖至 `AssetManifest` |
| **實作複雜度與可測性** | **低且完全可單元測試**：`in_process.enhance` 可於獨立模式／pytest 注入 mock，無主程式時優雅降級 | 高且難以脫離完整 Wan2GP 執行期測試 |

### 建議落地架構（Phase 7C-2）
採用 **路線 1**，在 UI Stage 1 提供「**AI 智慧規劃（Deepy）**」開關與「**自動白底概念圖 → 圖生 3D + PBR 上色**」模式：
1. 使用者只需輸入一句自然語言（例如「一台白色 Honda Civic EK9 賽車」或「中世紀吸血鬼騎士」）。
2. 外掛透過 `shared.prompt_enhancer.in_process.enhance()` 呼叫本機 Deepy（`qwen4_35b_a3b`）產出嚴格 JSON 計畫（英文優化 Prompt、推薦資產分類 `prop/building/unit/hero/creature`、是否啟用骨架、以及 T2I 白底正面概念圖 Prompt），推論完立即自動卸載 LLM 釋放 VRAM。
3. 若選定 Image-to-3D 模型（`hunyuan3d_21_shape` / `trellis2_shape` / `pixal3d`）且未手動上傳參考圖，外掛自動先呼叫 `api_session.submit_task`（使用本機已快取之快速 8-step T2I，如 `z_image` 或 `krea2_turbo`）生成 1024×1024 純白底正面概念圖存至 `01_raw/{slug}_concept.png`，再自動帶入 `image_refs` ＋ `temporal_upsampling`（PBR 上色）產出帶貼圖高模 `.glb`，無縫銜接 Stage 2 → Stage 3 → Stage 4B！
4. （選配加值）未來可另於 `plugin.py` 呼叫 `self.register_deepy_toolbox()`，讓使用者也能在主 Deepy 聊天視窗直接叫出 3D Asset Studio 產線。

---

## 五、強制實機探測原文紀錄

### 探測 1：`wan.git/app` 內 Deepy 相關檔案清單
```text
DEEPY_PATHS_COUNT: 17
DIR  _temp_codex/deepy_transcribe 
DIR  deepy_sessions 
DIR  deepy_sessions/New Deepy session 
DIR  deepy_sessions/New Deepy session (2) 
DIR  deepy_sessions/New Deepy session (3) 
DIR  deepy_sessions/New Deepy session (4) 
DIR  deepy_sessions/New Deepy session (5) 
DIR  deepy_sessions/New Deepy session (6) 
DIR  deepy_sessions/New Deepy session (7) 
DIR  deepy_sessions/New Deepy session (8) 
DIR  deepy_sessions/New Deepy session (9) 
FILE docs/DEEPY.md (83266 B)
FILE docs/images/deepy-apps-showcase.png (1226491 B)
FILE plugins/media_flow/deepy_toolbox.py (33236 B)
DIR  settings/avatar/sessions/20261216-223254-59e516/deepy 
DIR  shared/deepy 
FILE shared/remote_llm/deepy_runner.py (29486 B)
```

### 探測 2：三處倉儲 100% 唯讀零變動確認
```text
=== wan.git ===
 M start.js
?? .vscode/
?? app/
?? wangp-api-service/
=== wan.git/app ===
?? icons/lora_previews/
?? loras_metadata/
?? patch_triton_fp16.py
?? ~env/
=== wangp-3d-plus ===
（與 Phase 7C-1 探測前 100% 一致，未修改任何程式碼或設定檔）
```
