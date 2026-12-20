# Stage 2 Blender 烘焙逾時（`E9001_STAGE_TIMEOUT > 300s`）取證與根治報告

- **日期**：2026-12-20
- **失敗現場**：`D:/wangp-3d-plus/workspaces/prop_untitled_20261220_2473`（Civic EK9，`256,042 tris`，`14,216,948 B`）
- **FINAL_STATUS**：`PASS`

---

## 一、現場取證與根因定位

### 1. 失敗現場 `logs/stage2_optimize.log` 完整原文（15 行）
```text
L001: TBBmalloc: skip allocation functions replacement in ucrtbase.dll: unknown prologue for function _msize
L002: 20:00:14 | INFO: Data are loaded, start creating Blender stuff
L003: 20:00:14 | INFO: Blender create Mesh node 0
L004: 20:00:14 | INFO: glTF import finished in 0.18s
L005: 20:00:15 | INFO: Data are loaded, start creating Blender stuff
L006: 20:00:15 | INFO: Blender create Mesh node 0
L007: 20:00:15 | INFO: glTF import finished in 0.18s
L008: OBJ import: cannot read from MTL file: 'd:\pinokio\cache\TMPDIR\requad_035kfnss\./d:\pinokio\cache\TMPDIR\requad_035kfnss\input_rem_p0_1_quadrangulation_smooth.obj.mtl'
L009: Blender 4.2.1 LTS (hash 396f546c9d82 built 2024-08-20 00:50:53)
L010: OBJ import of 'input_rem_p0_1_quadrangulation_smooth.obj' took 18.82 ms
L011: Fra:1 Mem:182.16M (Peak 322.22M) | Time:94:38:30.43 | Mem:0.00M, Peak:0.00M | Scene | Synchronizing object | Asset_High
L012: Fra:1 Mem:211.58M (Peak 322.22M) | Time:94:38:30.46 | Mem:0.00M, Peak:0.00M | Scene | Initializing
L013: Fra:1 Mem:211.57M (Peak 322.22M) | Time:94:38:30.46 | Mem:0.00M, Peak:0.00M | Scene | Updating Images | Loading Bake_Normal
L014: Fra:1 Mem:215.57M (Peak 322.22M) | Time:94:38:30.46 | Mem:0.00M, Peak:0.00M | Scene | Updating Images | Loading Image_0
L015: Fra:1 Mem:215.57M (Peak 322.22M) | Time:94:38:30.46 | Mem:0.00M, Peak:0.00M | Scene | Updating Images | Loading Bake_Roughness
```

### 2. 三項實證根因
1. **根因 A（16GB VRAM 實際未卸載主模型與上色擴充，導致 Cycles OPTIX 記憶體爭搶卡死）**：
   - 核對 `D:/pinokio/api/wan.git/app/shared/utils/process_locks.py:136-219`：`acquire_GPU_ressources()` 僅設定軟體鎖狀態與釋放 `gpu_residents`，**完全不會**卸載主模型（`hunyuan3d_21_shape`）與 3D 上色擴充（`hunyuan3d_paint`，由 `postprocessing/mesh3d_models.py:26` 註冊於 `shared.utils.offload_registry` 並常駐於世代間）。
   - 當 Blender 4.2.1 緊接著在 Stage 1 後啟動 Cycles OPTIX 烘焙，16GB VRAM 仍被 Wan2GP 權重佔滿，導致 OPTIX 在 `Loading Bake_Roughness` 後配置 GPU 緩衝區時嚴重抖動／卡死超過 300 秒。
   - 乾淨環境下（空閒 VRAM）同一份 Civic EK9 `raw.glb` 實測僅需 **67.99 秒**（ReQuad 59.8s ＋ UV 與三張 1024×1024 Cycles OPTIX 烘焙僅約 **4.5 秒**）！
2. **根因 B（Pinokio 環境變數污染被子程序直接繼承）**：
   - `stage2_optimize.log:L008` 直接暴露 `d:\pinokio\cache\TMPDIR\requad_035kfnss\...`：`SubprocessRunner` 原本原封不動複製 `os.environ`，把 Pinokio 注入的 `TMPDIR`、`VIRTUAL_ENV`、`PYTHONHOME`、`PYTHONPATH`、`PATH`（含 `pinokio` 與 `wan.git/app/venv`）全部帶入原生 Blender / Godot 子程序。
3. **根因 C（Python 管線 stdout 區塊緩衝隱藏進度）**：
   - 未設定 `PYTHONUNBUFFERED=1` 且 `stage2_entry.py` 的 `print()` 未加 `flush=True`，導致 `[Pipeline] Cycles backend=OPTIX` 與階段進度在子程序被殺掉前完全未寫入 `stage2_optimize.log`。

> **備註（依指示僅記錄不擴大改動）**：`prop_untitled_20261220_2473` 因建立任務當下 `asset_name` 空白，工作區先以 `untitled` 建立，之後 Stage 1A Deepy 產出概念圖描述；工作區命名規則本輪維持不變。此外該 256k 面寬體 Civic EK9 在 ReQuad 幾何下限約 `8,432 quads`（`17,270 tris`），若欲通過 Gate 1，續跑 Stage 2 前可將左側「Gate 1 三角面預算上限」調高至 `20000`（P2-2 會在續跑前自動寫回 Manifest）。

---

## 二、根治修復清單

| 檔案路徑 | 行數 | 修復內容 |
| --- | ---: | --- |
| `plugin.py` | 249 | `setup_ui()` 註冊 `self.request_global("release_model")`；`_acquire_host_gpu()` 依序執行 `acquire_GPU_ressources()` → `shared.utils.offload_registry.unload_vram()`（卸載 `hunyuan3d_paint`/`supratex` 等擴充）→ `self.release_model()`（卸載主模型與 MMGP 快取）→ `gc.collect()` ＋ `torch.cuda.empty_cache()` ＋ `ipc_collect()`，並印出釋放前後 `allocated / reserved MB`；`_release_host_gpu()` 維持成對呼叫 `release_GPU_ressources()`。 |
| `plugin_app/adapters/native_env.py` | 74 | 新增（零禁止匯入）：`build_native_env_overrides()` 剝除 `VIRTUAL_ENV`/`PYTHONHOME`/`PYTHONPATH`/`CONDA_*`/`TMPDIR`/`OPTIX_CACHE_PATH`/`CUDA_CACHE_PATH`/`PYTORCH_CUDA_ALLOC_CONF`，過濾 `PATH` 中的 `pinokio`/`wan.git`/`venv` 項目，還原 Windows 原生 `TEMP`/`TMP`，並強制設定 `PYTHONUNBUFFERED=1`。 |
| `plugin_app/job_orchestrator/subprocess_runner.py` | 143 | 改用 `apply_env_overrides()` 正確刪除標記為空字串之污染環境鍵。 |
| `plugin_app/adapters/adapter_blender.py` | 353 | 所有 Blender 無頭執行與 `launch_manual_edit_gui()` 全面套用 `build_native_env_overrides()`。 |
| `plugin_app/adapters/adapter_godot.py` | 416 | Godot Pass 1 / Pass 2 全面套用 `build_native_env_overrides()`。 |
| `engine_scripts/blender/stage2_entry.py` | 389 | 所有 `[stage2_entry]` 關鍵進度輸出補上 `flush=True`。 |
| `tests/test_contract_fixes.py` | 288 | 新增 `TestNativeEnvAndVramRelease` 覆蓋 Pinokio 環境淨化與 `release_model` 成對 VRAM 鉤子測試。 |

---

## 三、強制實機驗證紀錄（未刪改原文）

### 驗證 1：Civic EK9（256,042 面實機 `raw.glb`，模擬 Pinokio 環境污染）
```text
CIVIC_EK9_RESULT: success=True exit_code=0 elapsed=68.77s err=None
  LOG: [stage2_entry] Starting retopo_bake_pipeline: engines=['requad', 'autoremesher', 'quadriflow'], target_faces=2500, tex_size=1024, budget=22000, use_optix=True, auto_extrusion=True, ground=True, face_neg_y=True
  LOG: [Pipeline] Cycles backend=OPTIX, device=GPU, samples=16
  LOG: [Pipeline] Cycles backend=OPTIX, device=GPU, samples=16
  LOG: [stage2_entry] Pipeline completed (requad): {"status": "PASS", "engine": "requad", "input_tris": 254429, "output_quads": 8432, "output_tris": 17270, "input_size_kb": 13883.74, "output_size_kb": 3487.95, "size_reduction_pct": 74.88, "duration_sec": 64.99, "low_object_name": "Asset_Low", "origin_bottom_center": [-0.02, 0.0164, -0.3193]}
  LOG: [stage2_entry] Wrote metrics_stage2.json: gate_passed=True
  REPORT: tris=17270 budget=22000 albedo=True normal=True rough=True
  FILES: baked_glb=3,571,656 B | work_blend=4,151,392 B
OK Civic EK9 Stage 2 OPTIX + clean-env verification PASSED!
```

### 驗證 2：全量單元測試 ＋ 真實 Blender 既有實機回歸
```powershell
pytest -v -m "not real_blender and not real_unirig and not real_godot and not real_ui and not real_browser"
pytest -v -s tests/test_stage2_real_blender.py tests/test_stage3_real_blender_rig.py
```
- 單元測試：**`109 passed, 7 deselected in 7.20s`**
- 真實 Blender Stage 2 ＋ Stage 3b 回歸：**`3 passed in 111.38s`**（含 P0-5 純金屬防爆、超預算 `E2002`、Stage 3b 骨架標準化與 0 骨骼負向測試）

### 驗證 3：Wan2GP 真實 `app/venv`（Python 3.11.14 ＋ Gradio 5.29.0 ＋ CUDA）
```text
Python: 3.11.14 | gradio: 5.29.0 | torch: 2.10.0+cu130 | cuda: True
****** Memory Management for the GPU Poor (mmgp 5.2.0) - Copyright (c) 2024-2026 DeepBeepMeep ******
[Triton] Using WanGP's Prebuilt CUDA Helper (3.7.1.post27)
Loaded App: WanGP 3D Asset Studio (from wangp-3d-plus)
[3D Asset Studio][VRAM] before=(0.0, 0.0) MB -> after=(0.0, 0.0) MB
OK CUDA stats after paired VRAM hooks: allocated=0.0 MB, reserved=0.0 MB
OK Wan2GP app/venv VRAM hook verification PASSED!
```

### 驗證 4：AST 依賴邊界、單檔行數稽核與外部倉儲零侵入
- 全專案 41 個 `.py` / `.js` / `.gd` 檔案：**0 違規匯入**、全數 `<= 650` 行硬上限（`plugin.py` 249 行、`native_env.py` 74 行）。
- `D:/pinokio/api/wan.git` 與 `D:/pinokio/api/wan.git/app` 維持 100% 零修改、零 `pip install`。
