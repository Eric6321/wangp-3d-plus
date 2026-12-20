# 全管線輸入／輸出資料契約總體檢報告（Full-Pipeline Data Contract Audit）

- **稽核日期**：2026-12-20
- **稽核範圍**：`D:/wangp-3d-plus`（全管線 UI → Schema → Controller → Orchestrator → Adapters → Engine Scripts）、`D:/pinokio/api/wan.git/app`（唯讀）、`E:/blender_plugin/lowpoly_remesher`（唯讀）
- **稽核模式**：純唯讀盤點，未修改任何程式碼或外部檔案

---

## 一、表 1：Wan2GP 全部 3D 模型輸入／輸出規格總表

透過掃描 `D:/pinokio/api/wan.git/app/defaults/*.json` 與 `models/*/*handler*.py`、`wgp.py`、`shared/api.py`、`shared/api_webui.py`，盤點出本機 Wan2GP 所有會設定 `mesh_outputs: True` 的 3D 模型（共 **18 個**）：

| 模型 ID（`defaults/*.json`） | 顯示名稱 | 類型 | 必填輸入（`wgp.py` / Handler 實證） | 關鍵選填參數 | 預設輸出是否含 PBR 貼圖／UV | 二段式上色需求（`temporal_upsampling`） | 輸出檔案格式與 `submit_task` 抓檔風險 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `qwen35_glb_coder` | Qwen3.5 GLB 3D Coder 4B | Text-to-3D（可選圖） | `prompt`（純文字模式）；若啟用 `vision` 組態則須 `image_refs: [path]`（`glb_coder_handler.py:49-54`） | `seed`、`prompt_enhancer` | **視程式碼生成而定**（多為節點材質／純色 PBR，未必含外部貼圖影像） | 無（`mesh_postprocessing: False`） | `.glb`（`wgp.py:9659-9661`），`generated_files` 含 `.glb`；需篩選 `.glb` |
| `hunyuan3d_21_shape` | Hunyuan3D 2.1 Shape 3B | Image-to-3D（純幾何） | `image_refs: [path]`（`one_image_ref_needed: True`, `hunyuan3d_handler.py:97`） | `prompt`、`seed`、`num_inference_steps`(30)、`guidance_scale`(5.0)、`custom_settings.octree_resolution`(256) | **否（純幾何白模，無貼圖）** | **需要**：傳入 `temporal_upsampling="hunyuan3d_paint"`（或 `supratex_texture`）可於同一次 `submit_task` 自動串接 PBR 上色（`hunyuan3d_handler.py:11,57-71`, `wgp.py:9591`） | `.glb`（`wgp.py:9704-9715`） |
| `hunyuan3d_21_paint` | Hunyuan3D 2.1 Paint 2B | Mesh-to-Textured-3D | `image_refs: [path]` ＋ `custom_guide`（輸入網格 `.glb/.obj/.ply/.stl`，`hunyuan3d_handler.py:97,119`） | `guidance_scale`(3.0)、`seed`、`custom_settings.{texture_views, texture_size, max_faces}` | **是（PBR BaseColor + Metallic/Roughness）** | 本身為上色模型 | `.glb` |
| `pixal3d` | Pixal3D Shape 3x1.3B | Image-to-3D（純幾何） | `image_refs: [path]`（`supratex_handler.py:91`） | `prompt`、`seed`、`num_inference_steps`(12)、`guidance_scale`(7.5) | **否（純幾何白模）** | **需要**：傳入 `temporal_upsampling="supratex_texture"`（`supratex_handler.py:64-65`） | `.glb` |
| `pixal3d_mv_shape` | Pixal3D Multi-View Shape | Multi-View Image-to-3D | `image_refs: list[str]`（1～4 視角圖，`supratex_handler.py:139-140`） | `prompt`、`seed`、`num_inference_steps`(12)、`guidance_scale`(7.5) | **否（純幾何白模）** | **需要**：`temporal_upsampling="supratex_texture"` | `.glb` |
| `pixal3d_texture` | Pixal3D Native Texture | Mesh-to-Textured-3D | `image_refs: [path]` ＋ `custom_guide`（輸入網格，`supratex_handler.py:91,111`） | `seed`、`num_inference_steps`(12)、`guidance_scale`(1.0) | **是（PBR 貼圖）** | 本身為上色模型 | `.glb` |
| `supratex_texture` | SUPRA-Tex Texturer 2.1B | Mesh-to-Textured-3D | `image_refs: [path]` ＋ `custom_guide`（輸入網格，`supratex_handler.py:91,111`） | `seed`、`num_inference_steps`(25)、`custom_settings.{max_faces, texture_size}` | **是（PBR 貼圖）** | 本身為上色模型 | `.glb` |
| `trellis2_shape` | TRELLIS.2 Shape 4B | Image-to-3D（純幾何） | `image_refs: [path]`（`trellis2_handler.py:67`） | `seed`、`num_inference_steps`(12)、`guidance_scale`(7.5)、`model_mode`(0/1/2) | **否（純幾何白模）** | **需要**：傳入 `temporal_upsampling="trellis2_texture"`（`trellis2_handler.py:12,39-41`） | `.glb` |
| `trellis2_texture` | TRELLIS.2 Texture 2.6B | Mesh-to-Textured-3D | `image_refs: [path]` ＋ `custom_guide`（輸入網格，`trellis2_handler.py:67,85`） | `seed`、`num_inference_steps`(12)、`guidance_scale`(1.0) | **是（近似 PBR 貼圖）** | 本身為上色模型 | `.glb` |
| `triposg` | TripoSG 1.5B | Image-to-3D（純幾何） | `image_refs: [path]`（`triposg_handler.py:97`） | `seed`、`num_inference_steps`(50)、`guidance_scale`(7.0) | **否（純幾何白模）** | 可掛 `temporal_upsampling` 上色 | `.glb` |
| `partcrafter` | PartCrafter 1.5B | Image-to-3D（分件幾何） | `image_refs: [path]`（`triposg_handler.py:97`） | `seed`、`num_inference_steps`(50)、`guidance_scale`(7.0) | **否（多分件純幾何）** | `mesh_postprocessing: False`（防合併分件） | `.glb` |
| `hi3d` | Hi3D v1.0 Mesh Refiner | Mesh Refiner（幾何細化） | `image_refs: [path]` ＋ `custom_guide`（輸入網格，`hi3d_handler.py:49,61`） | `seed`、`num_inference_steps`(25) | **否（純幾何細化）** | 需另接上色 | `.glb` |
| `geosam2` | GeoSAM2 3D Part Segmentation | Mesh 分割 | `custom_guide`（輸入網格，`triposg_handler.py:76`） | `prompt`、`alt_prompt`、`seed` | 依輸入網格 | 無（`mesh_postprocessing: False`） | `.glb` |
| `animate_any_mesh` | AnimateAnyMesh | Mesh 變形動畫 | `custom_guide`（輸入網格，`animate_any_mesh_handler.py:51`）＋ `prompt` | `num_inference_steps`(63)、`guidance_scale`(3.0) | 保留輸入網格材質 | 無（`mesh_postprocessing: False`） | `.glb`（含 16 幀 Morph Target） |
| `triposplat` / `triposplat_idol` | TripoSplat / Speridlabs Idol | Image-to-Gaussian-Splat | `image_refs: [path]`（`triposplat_handler.py:47`） | `seed`、`num_inference_steps`、`guidance_scale`、`flow_shift` | **不適用（Gaussian Splats）** | 無（`mesh_postprocessing: False`） | **`.ply`（非 `.glb`！`wgp.py:9660`）** → 直接進 Gate 0 必炸 |
| `moge2` | MoGe-2 ViT-L Photo to 3D | 單圖深度重建 | `image_refs: [path]`（`recon3d_handler.py:77`） | `model_mode`: `"points"`（預設）或 `"mesh"`（`models/recon3d/settings.py:3`） | `mesh` 模式含照片貼圖；`points` 模式為點雲 | 無 | **預設 `.ply`**，`model_mode="mesh"` 才輸出 `.glb` |
| `da3_points` / `mapanything` / `lingbot_map2` / `grog3d` | DepthAnything3 / MapAnything / LingBot / Grog3D | 多圖／影片場景重建 | `image_refs`（或影片來源，`recon3d_handler.py:83`） | `prompt` | 點雲／場景重建 | 無 | 多數為 `.ply`（視模型模式） |
| `worldmirror_2` | WorldMirror 2.0 1.2B | 場景重建 | `image_refs`（`worldmirror_handler.py:41`） | `model_mode`、`prompt` | 場景重建 | 無 | `.glb` / `.ply` |

> **註**：`fun_camera_1.3B`、`uni3c`、`scail` 雖於關鍵字掃描中出現，但皆為 2D 影片攝影機／姿態控制模型（無 `mesh_outputs`），不屬於 3D 網格生成模型。

### `submit_task` 輸出結構與抓檔機制實證
- `wgp.py:9659-9661`：`elif mesh_outputs: extension = "glb" if splats is None else "ply"; output_dir = mesh_save_path`
- `wgp.py:9704-9715`：逐一將每個 `meshes` 寫入 `asset_path`（`.glb` 或 `.ply`），並呼叫 `save_preview(preview, asset_path)` 另存預覽縮圖，將 `asset_path` 加入 `video_path` 清單回報至 gallery 與 `api_webui.py:423-485`。
- `shared/api_webui.py:283`：`generated_files = [path for client_id in self._client_ids for path in self._outputs_by_client_id.get(client_id, [])]`。
- **現有缺陷（`plugin.py:187`）**：目前寫死 `return Path(result.generated_files[0])`，未檢查副檔名是否為 `.glb`，若 `generated_files` 含 `.ply` 或非 `.glb` 伴隨檔案會直接送進 Gate 0 失敗。

---

## 二、表 2：全管線（Stage 1 ～ Publish）端對端欄位追蹤矩陣

| 階段 | 欄位名稱 | UI 元件（`tab_panels.py` / `wangp_tab.py`） | Pydantic Schema（`configs.py`） | Controller / Orchestrator | Adapter / Plugin | Engine Script | 狀態判定 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Stage 1 | `mode` | `s1_mode` (`tab_panels.py:51`) | `Stage1Config.mode` (`configs.py:69`) | `orchestrator.py:310-325` | `adapter_wangp.py` | — | `OK` |
| Stage 1 | `external_source_path` | `s1_external_path` (`tab_panels.py:56`) | `Stage1Config.external_source_path` (`configs.py:74`) | 透傳 | `adapter_wangp.py` | — | `OK` |
| Stage 1 | `generator_model` | `s1_model` (`tab_panels.py:60`) | `Stage1Config.generator_model` (**預設仍為 `"hunyuan3d_v2"`**, `configs.py:72`) | 透傳 | `plugin.py:160`（別名轉 `hunyuan3d_21_shape`） | Wan2GP `submit_task` | `TYPE_OR_KEY_MISMATCH`（Schema 預設仍為舊名） |
| Stage 1 | `prompt` | `s1_prompt` (`tab_panels.py:65`) | `Stage1Config.prompt` (`configs.py:70`) | 透傳 | `plugin.py:179` | Wan2GP `submit_task` | `OK` |
| Stage 1 | `reference_image_path` | `s1_ref_image` (`tab_panels.py:66`) | `Stage1Config.reference_image_path` (`configs.py:71`) | 透傳 | `plugin.py:183`（`image_refs: [str(...)]`） | Wan2GP `submit_task` | `STAGE_HANDOFF_GAP`（`qwen35_glb_coder` 帶圖時缺 `vision` 切換） |
| Stage 1 | `seed` | `s1_seed` (`tab_panels.py:70`) | `Stage1Config.seed` (`configs.py:73`) | 透傳 | `plugin.py:180` | Wan2GP `submit_task` | `OK` |
| Stage 1 | 二段式 PBR 上色（`temporal_upsampling`） | **無 UI 元件** | **Schema 未定義** | 無 | **未傳送**（`plugin.py:177-184`） | Wan2GP `wgp.py:9591` | `MISSING_INPUT`（導致 `hunyuan3d_21_shape` / `pixal3d` 產白模） |
| Stage 2 | `preset` | 無獨立元件（由 `category` 決定） | `Stage2Config.preset` (`configs.py:88`) | 透傳 | 寫入 `stage2_job.json` | **`stage2_entry.py` 未使用** | `DEAD_PARAM` |
| Stage 2 | `target_faces` | `s2_target_faces` (`tab_panels.py:74`) | `Stage2Config.target_faces` (`configs.py:89`) | 透傳 | 寫入 `stage2_job.json` | `stage2_entry.py:187,198` → `retopo_bake_pipeline.py:420` | `OK` |
| Stage 2 | `budget_max_triangles` | `s2_budget_tris` (`tab_panels.py:75`) | `Stage2Config.budget_max_triangles` (`configs.py:90`) | 透傳 | `adapter_blender.py:62` | `stage2_entry.py:185,233` | `OK` |
| Stage 2 | `remesh_engine` | `s2_engine` (`tab_panels.py:77`) | `Stage2Config.remesh_engine` (`configs.py:91`) | 透傳 | 寫入 `stage2_job.json` | `stage2_entry.py:188,197` → `retopo_bake_pipeline.py:155-171` | `OK`（單一引擎正常，但缺 fallback） |
| Stage 2 | `remesh_fallback_order` | 無 | `PresetsFileConfig.remesh_fallback_order` (`configs.py:148`) | 未傳遞 | 未使用 | 未使用 | `DEAD_PARAM` |
| Stage 2 | `texture_size` | `s2_tex_size` (`tab_panels.py:82`) | `Stage2Config.texture_size` (`configs.py:92`) | 透傳 | 寫入 `stage2_job.json` | `stage2_entry.py:186,199,224` → `retopo_bake_pipeline.py:227-235` | `OK` |
| Stage 2 | `use_optix` | `s2_use_optix` (`tab_panels.py:87`) | `Stage2Config.use_optix` (`configs.py:93`) | 透傳 | 寫入 `stage2_job.json` | **`stage2_entry.py` 未讀取；`retopo_bake_pipeline.py:66-78` 寫死 OPTIX→CUDA** | `DEAD_PARAM` |
| Stage 2 | `auto_extrusion` | **UI 未暴露** | `Stage2Config.auto_extrusion` (`configs.py:94`) | 透傳 | 寫入 `stage2_job.json` | **`stage2_entry.py:200` 寫死 `extrusion=0.0`** | `DEAD_PARAM` |
| Stage 2 | `ground_to_origin` | **UI 未暴露** | `Stage2Config.ground_to_origin` (`configs.py:95`) | 透傳 | 寫入 `stage2_job.json` | **`retopo_bake_pipeline.py:424` 寫死 `True`** | `DEAD_PARAM` |
| Stage 2 | `face_negative_y` | **UI 未暴露** | `Stage2Config.face_negative_y` (`configs.py:96`) | 透傳 | 寫入 `stage2_job.json` | **兩端皆未實作** | `DEAD_PARAM` |
| Stage 3 | `enabled` | `s3_enabled` (`tab_panels.py:91`) | `Stage3Config.enabled` (`configs.py:102`) | `orchestrator.py:225` | 決定是否跳過 Stage 3 | — | `OK` |
| Stage 3 | `engine` | **UI 未暴露** | `Stage3Config.engine` (`configs.py:103`) | `orchestrator.py:405`（僅作 log 標籤） | `adapter_unirig.py` 未分流 | `unirig_worker.py` | `DEAD_PARAM`（未依 `auto_rig_pro`/`manual_blender` 分流） |
| Stage 3 | `seed` | `s3_seed` (`tab_panels.py:92`) | `Stage3Config.seed` (`configs.py:104`) | `orchestrator.py:385,406` | `adapter_unirig.py:61` / `adapter_blender.py:292` | `unirig_worker.py:55,79,98` | `OK`（新建任務生效；續跑修改 UI 不生效見 P2-2） |
| Stage 3 | `preserve_textures` | **UI 未暴露** | `Stage3Config.preserve_textures` (`configs.py:105`) | 未傳遞給 `normalize_rigged_asset` | **`adapter_blender.py:293` 寫死 `True`** | `normalize_rig_for_godot.py:242` | `DEAD_PARAM` |
| Stage 3 | `auto_normalize_blender` | **UI 未暴露** | `Stage3Config.auto_normalize_blender` (`configs.py:106`) | **`orchestrator.py:400` 寫死必執行** | — | — | `DEAD_PARAM` |
| Stage 3 | Manual Edit 匯出路徑 | `btn_manual_open` / `btn_manual_sync` (`tab_panels.py:94-95`) | — | `orchestrator.py:134` 與 `:146` 皆為 `03_rigged/{slug}_rigged.glb` | `adapter_blender.py:324-339` | `manual_edit_helper.py:30` / `verify_manual_rig.py` | `OK`（路徑 100% 一致；但 UI 未顯示路徑與 Gate 2 規則，見 P2-3） |
| Stage 4B | `distances_m` | `s4b_distances` (`tab_panels.py:98`, 逗號字串) | `Stage4BConfig.distances_m` (`configs.py:113`) | 透傳 | `adapter_godot.py:224,239` | `lod_inspector.gd:26-34` | `OK`（`_parse_distances` 轉 `list[float]`，但輸入非數字時 UI 未 try/except） |
| Stage 4B | `mesh_lod_threshold` | `s4b_lod_threshold` (`tab_panels.py:100`) | `Stage4BConfig.mesh_lod_threshold` (`configs.py:114`) | 透傳 | `adapter_godot.py:240,342` | `lod_inspector.gd:36,158` | `OK` |
| Stage 4B | `resolution` | **UI 未暴露** | `Stage4BConfig.resolution` (`configs.py:115`) | 透傳 | `adapter_godot.py:223,233` | Godot CLI `--resolution` | `OK`（Schema→Godot 正常，UI 未暴露） |
| Stage 4B | `disable_lod_for_export` | `s4b_disable_lod_export` (`tab_panels.py:101`) | `Stage4BConfig.disable_lod_for_export` (`configs.py:116`) | 透傳 | `adapter_godot.py:400` | `*.import.tmpl` `{{GENERATE_LODS}}` | `OK` |
| Stage 4B | `clean_import_cache` | **UI 未暴露** | `Stage4BConfig.clean_import_cache` (`configs.py:117`) | 透傳 | `adapter_godot.py:148-149` | — | `OK`（Schema→Adapter 正常，UI 未暴露） |
| Stage 4B | `import_template` | 隨 `category` 預設帶入 | `Stage4BConfig.import_template` (`configs.py:118`) | 透傳 | `adapter_godot.py:389` | `static_prop.import.tmpl` / `rigged_character.import.tmpl` | `OK` |
| Publish | `target_project_dir` / `relative_subdir` | `publish_target` / `publish_subdir` (`tab_panels.py:102-103`) | `runtime_env.paths.default_publish_target` | `orchestrator.py:181-215` | `adapter_godot.py:378-412` | `res://{rel_posix}/{slug}.glb` | `OK`（`.import` 合法；UI `on_publish` 缺例外捕獲見 P1-4） |

---

## 三、問題總清單（依嚴重度排序）

### P0 必炸（會直接導致任務失敗或產出不可用資產）

1. **[P0-1] Image-to-3D 模型（`hunyuan3d_21_shape`、`pixal3d`、`trellis2_shape`）未串接 Wan2GP 內建二段式 PBR 上色，產出純幾何白模導致 Stage 2 烘焙失效或全灰／全黑**
   - **證據**：
     - `D:/pinokio/api/wan.git/app/models/hunyuan3d/hunyuan3d_handler.py:9,11,56-71`
     - `D:/pinokio/api/wan.git/app/models/supratex/supratex_handler.py:64-65`
     - `D:/pinokio/api/wan.git/app/models/trellis2/trellis2_handler.py:10-12,39-41`
     - `D:/pinokio/api/wan.git/app/wgp.py:9591-9597`
     - `D:/wangp-3d-plus/plugin.py:177-184`
     - `E:/blender_plugin/lowpoly_remesher/scripts/blender/retopo_bake_pipeline.py:217-273`
   - **影響**：`plugin.py` 呼叫 `submit_task` 時未帶 `temporal_upsampling`（如 `"hunyuan3d_paint"` / `"supratex_texture"` / `"trellis2_texture"`），因此 `hunyuan3d_21_shape` / `pixal3d` 永遠只輸出無 UV、無貼圖白模；進 Stage 2 後烘焙失去意義，甚至於金屬材質／無節點情境下烘出全黑 Albedo 觸發 `E2003_BLACK_TEXTURE_GATE1`。

2. **[P0-2] `plugin.py:187` 盲取 `result.generated_files[0]`，未篩選 `.glb` 副檔名**
   - **證據**：`D:/wangp-3d-plus/plugin.py:187`、`D:/pinokio/api/wan.git/app/wgp.py:9659-9661,9704-9715`、`shared/api_webui.py:283`。
   - **影響**：若模型輸出 `.ply`（如 `triposplat`、`moge2` 預設）或多檔案清單中首項非 `.glb`，會直接送進 `WanGPAdapter._inspect_raw_glb()` 失敗（`E1002_INVALID_GLB_GATE0`）。

3. **[P0-3] `qwen35_glb_coder` 上傳參考圖時未切換 `vision` 模式**
   - **證據**：`D:/pinokio/api/wan.git/app/models/glb_coder/glb_coder_handler.py:49-54`、`D:/wangp-3d-plus/plugin.py:177-184`。
   - **影響**：`qwen35_glb_coder` 預設為 `"Text Only"`，僅在啟用 `system_configs2["vision"]`（`glb_coder_vision: True`）時才載入視覺編碼器接受 `image_refs`；直接附圖呼叫可能被 Wan2GP 拒絕或靜默忽略參考圖。

4. **[P0-4] `Stage1Config.generator_model` 預設值仍為廢棄名稱 `"hunyuan3d_v2"`**
   - **證據**：`D:/wangp-3d-plus/plugin_app/core_schemas/configs.py:72`。
   - **影響**：經由 REST API（`POST /studio/jobs`）或 Python 呼叫建立 `Stage1Config(mode="wangp_generate", prompt="...")` 時，預設會落到 `"hunyuan3d_v2"` → 別名轉成需要參考圖的 `hunyuan3d_21_shape` 而直接報錯。

5. **[P0-5] Stage 2 缺乏對「無貼圖白模／金屬度 1.0 材質」的防爆烘焙處理**
   - **證據**：`E:/blender_plugin/lowpoly_remesher/scripts/blender/retopo_bake_pipeline.py:217-273`、`D:/wangp-3d-plus/engine_scripts/blender/stage2_entry.py:124-131`、`verify_glb_metrics.py:86`。
   - **影響**：`retopo_bake_pipeline.py` 假設高模必含非黑漫反射（Diffuse）著色；若 Stage 1 來源（例如 `qwen35_glb_coder` 生成純金屬物件 `metallic=1.0` 或無材質白模）進入烘焙，Cycles `DIFFUSE` 會烘出全黑像素，立即觸發 `E2003_BLACK_TEXTURE_GATE1`。

---

### P1 功能失效、無效參數（`DEAD_PARAM`）或跨階段銜接缺口

1. **[P1-1] `Stage2Config` 5 個欄位與 `remesh_fallback_order` 為 `DEAD_PARAM`**
   - **證據**：
     - `use_optix`：`tab_panels.py:87` 有 UI 勾選框，但 `stage2_entry.py:181-202` 未讀取、`retopo_bake_pipeline.py:66-78` 寫死 OPTIX→CUDA。
     - `auto_extrusion`：`configs.py:94` 定義，但 `stage2_entry.py:200` 寫死 `extrusion=0.0`。
     - `ground_to_origin`：`configs.py:95` 定義，但 `retopo_bake_pipeline.py:424` 寫死 `ground_to_world_origin=True`。
     - `face_negative_y`：`configs.py:96` 定義，全程未實作模型朝向 `-Y` 轉正。
     - `preset`：`configs.py:88` 定義，`stage2_entry.py` 未使用。
     - `remesh_fallback_order`：`configs/presets.yaml` 與 `configs.py:148` 定義，但 `adapter_blender.py` / `stage2_entry.py` 失敗時不會依序降級重試。

2. **[P1-2] `Stage3Config` 3 個欄位為 `DEAD_PARAM`**
   - **證據**：
     - `preserve_textures`：`adapter_blender.py:293` 寫死 `"preserve_textures": True`，未從 `manifest.stage3_config` 傳入。
     - `auto_normalize_blender`：`orchestrator.py:400` 寫死必執行 `normalize_rigged_asset()`。
     - `engine`：`orchestrator.py:405` 僅作字串紀錄，未依 `auto_rig_pro` / `manual_blender` 分流。

3. **[P1-3] Godot 4 `lod_inspector.gd` 對動態角色與未轉正模型的攝影機取景風險**
   - **證據**：`D:/wangp-3d-plus/engine_scripts/godot_sandbox/scripts/lod_inspector.gd:96-112,172`。
   - **影響**：`lod_inspector.gd:172` 固定將攝影機置於 `-Z`（`center + Vector3(0, bounds.size.y * 0.12, -cam_dist)`）假設模型正面已對齊 `-Z`；因 Stage 2 `face_negative_y` 未實作，若來源模型朝向不一致或綁定骨架存在額外 Root 變換，將拍攝到側面／背面；此外 `mi.get_aabb()` 在含 `Skeleton3D` 蒙皮角色上須確保無額外非單位骨架縮放偏移。

4. **[P1-4] Gradio 事件處理器（`on_resume`、`on_manual_open`、`on_manual_sync`、`on_publish`、`_parse_distances`）缺少 `try/except` 保護**
   - **證據**：`D:/wangp-3d-plus/plugin_app/frontend/wangp_tab.py:32-33,204-232`。
   - **影響**：輸入非數字距離（如 `"2, abc"`）、在非 `VERIFIED` 狀態按發佈、或未先跑 Stage 2 就按「在 Blender 精修」時，Gradio 會拋出未捕獲例外而非在 `status_box` 顯示友善錯誤訊息。

---

### P2 體驗與歷史資產回填缺口

1. **[P2-1] 切換歷史資產（`on_select_job`）完全不回填左側表單欄位**
   - **證據**：`D:/wangp-3d-plus/plugin_app/frontend/wangp_tab.py:108-123,254-262`。
   - **影響**：切換歷史資產時，左側所有輸入（包含剛新增的 `s1_model`、`s1_ref_image`、`s1_prompt`、`s1_mode` 及 Stage 2/3/4B 參數）均不會同步為該資產的 `asset_manifest.json` 設定。

2. **[P2-2] 「從指定階段續跑（`on_resume`）」不會將左側修改後的新參數寫回 Manifest**
   - **證據**：`D:/wangp-3d-plus/plugin_app/frontend/wangp_tab.py:204-208,298-302`。
   - **影響**：使用者調整 `s3_seed` 或 `s2_target_faces` 後按「從指定階段續跑」，後端仍會使用舊的 Manifest 參數重跑，導致調整無效。

3. **[P2-3] 人工精修（Stage 3 Manual Edit）在 UI 缺少目標匯出路徑與 Gate 2 條件提示**
   - **證據**：`orchestrator.py:134,146`、`manual_edit_helper.py:30`、`wangp_tab.py:216-219`。
   - **影響**：後端與 `manual_edit_helper.py` 路徑 100% 一致（皆為 `03_rigged/{slug}_rigged.glb`），但 UI 僅顯示 PID，未直接印出目標路徑與 Gate 2 五大條件（變形骨骼 ≥ 1、根骨骼 ≥ 1、無循環、無負縮放、無權重頂點 ≤ 5%、保留 Base Color 貼圖）。

4. **[P2-4] Schema 已定義但 UI 未暴露的欄位彙整**
   - `Stage2Config`：`preset`, `auto_extrusion`, `ground_to_origin`, `face_negative_y`
   - `Stage3Config`：`engine`, `preserve_textures`, `auto_normalize_blender`, `export_format`
   - `Stage4BConfig`：`resolution`, `clean_import_cache`, `import_template`

---

## 四、強制實機探測原文紀錄

### 探測 1：Wan2GP `defaults/*.json` 全部 3D 模型掃描原文
```text
=== animate_any_mesh.json ===
  name: AnimateAnyMesh Text to Mesh Animation
  architecture: animate_any_mesh
  image_prompt_types_allowed: None
  top_keys: ['batch_size', 'guidance_scale', 'model', 'num_inference_steps', 'prompt']
  default[prompt]: 'The dragon flaps its wings and flies'
  default[num_inference_steps]: 63
  default[guidance_scale]: 3.0
=== da3_points.json ===
  name: Depth Anything 3 Points
  architecture: da3_points
  image_prompt_types_allowed: None
  top_keys: ['batch_size', 'model', 'prompt']
  default[prompt]: 'Room walkthrough scan'
=== geosam2.json ===
  name: GeoSAM2 3D Part Segmentation
  architecture: geosam2
  image_prompt_types_allowed: None
  top_keys: ['alt_prompt', 'batch_size', 'custom_settings', 'image_mode', 'model', 'prompt', 'seed', 'video_prompt_type']
  default[prompt]: 'segmented mesh'
  default[seed]: 3
=== grog3d.json ===
  name: Grog3D Scene Completion
  architecture: grog3d
  image_prompt_types_allowed: None
  top_keys: ['batch_size', 'model', 'prompt']
  default[prompt]: 'Living room'
=== hi3d.json ===
  name: Hi3D v1.0 Mesh Refiner 2x1.8B
  architecture: hi3d
  image_prompt_types_allowed: None
  top_keys: ['batch_size', 'custom_settings', 'image_mode', 'model', 'num_inference_steps', 'prompt', 'seed', 'video_prompt_type']
  default[prompt]: 'Refined armchair'
  default[num_inference_steps]: 25
  default[seed]: 0
=== hunyuan3d_21_paint.json ===
  name: Hunyuan3D 2.1 Paint 2B
  architecture: hunyuan3d_21_paint
  image_prompt_types_allowed: None
  top_keys: ['batch_size', 'custom_settings', 'guidance_scale', 'image_mode', 'model', 'prompt', 'seed', 'video_prompt_type']
  default[prompt]: 'red toy robot'
  default[guidance_scale]: 3.0
  default[seed]: 1234
=== hunyuan3d_21_shape.json ===
  name: Hunyuan3D 2.1 Shape 3B
  architecture: hunyuan3d_21_shape
  image_prompt_types_allowed: None
  top_keys: ['batch_size', 'custom_settings', 'guidance_scale', 'image_mode', 'model', 'num_inference_steps', 'prompt', 'seed', 'video_prompt_type']
  default[prompt]: 'red toy robot'
  default[num_inference_steps]: 30
  default[guidance_scale]: 5.0
  default[seed]: 1234
=== lingbot_map2.json ===
  name: LingBot-Map 2.0 Base Streaming
  architecture: lingbot_map2
  image_prompt_types_allowed: None
  top_keys: ['batch_size', 'model', 'prompt']
  default[prompt]: 'Courtyard walk'
=== mapanything.json ===
  name: MapAnything Multi-View Reconstruction
  architecture: mapanything
  image_prompt_types_allowed: None
  top_keys: ['batch_size', 'model', 'prompt']
  default[prompt]: 'Courtyard scan'
=== moge2.json ===
  name: MoGe-2 ViT-L Photo to 3D
  architecture: moge2
  image_prompt_types_allowed: None
  top_keys: ['batch_size', 'model', 'model_mode', 'prompt']
  default[prompt]: 'Street corner scan'
=== partcrafter.json ===
  name: PartCrafter 1.5B
  architecture: partcrafter
  image_prompt_types_allowed: None
  top_keys: ['batch_size', 'custom_settings', 'guidance_scale', 'image_mode', 'model', 'num_inference_steps', 'prompt', 'seed', 'video_prompt_type']
  default[prompt]: 'red toy robot'
  default[num_inference_steps]: 50
  default[guidance_scale]: 7.0
  default[seed]: 0
=== pixal3d.json ===
  name: Pixal3D Shape 3x1.3B
  architecture: pixal3d
  image_prompt_types_allowed: None
  top_keys: ['batch_size', 'custom_settings', 'guidance_scale', 'image_mode', 'model', 'num_inference_steps', 'prompt', 'seed', 'video_prompt_type']
  default[prompt]: 'Pitcher plant'
  default[num_inference_steps]: 12
  default[guidance_scale]: 7.5
  default[seed]: 42
=== pixal3d_mv_shape.json ===
  name: Pixal3D Multi-View Shape
  architecture: pixal3d_mv_shape
  image_prompt_types_allowed: None
  top_keys: ['batch_size', 'custom_settings', 'guidance_scale', 'image_mode', 'model', 'num_inference_steps', 'prompt', 'seed', 'video_prompt_type']
  default[prompt]: 'Painted ceramic pitcher with a blue handle'
  default[num_inference_steps]: 12
  default[guidance_scale]: 7.5
  default[seed]: 42
=== pixal3d_texture.json ===
  name: Pixal3D Native Texture
  architecture: pixal3d_texture
  image_prompt_types_allowed: None
  top_keys: ['batch_size', 'custom_settings', 'guidance_scale', 'image_mode', 'model', 'num_inference_steps', 'prompt', 'seed', 'video_prompt_type']
  default[prompt]: 'Painted ceramic pitcher with a blue handle'
  default[num_inference_steps]: 12
  default[guidance_scale]: 1.0
  default[seed]: 42
=== qwen35_glb_coder.json ===
  name: Qwen3.5 GLB 3D Coder 4B
  architecture: qwen35_glb_coder
  image_prompt_types_allowed: None
  top_keys: ['batch_size', 'custom_settings', 'image_mode', 'model', 'prompt', 'prompt_enhancer', 'seed', 'video_prompt_type']
  default[prompt]: 'A low-poly treasure chest with dark oak panels, two brass bands and a large brass lock.'
  default[seed]: 42
=== supratex_texture.json ===
  name: SUPRA-Tex Texturer 2.1B
  architecture: supratex_texture
  image_prompt_types_allowed: None
  top_keys: ['batch_size', 'custom_settings', 'image_mode', 'model', 'num_inference_steps', 'prompt', 'seed', 'video_prompt_type']
  default[prompt]: 'Textured pitcher plant'
  default[num_inference_steps]: 25
  default[seed]: 42
=== trellis2_shape.json ===
  name: TRELLIS.2 Shape 4B
  architecture: trellis2_shape
  image_prompt_types_allowed: None
  top_keys: ['batch_size', 'custom_settings', 'guidance_scale', 'model', 'model_mode', 'num_inference_steps', 'prompt']
  default[prompt]: 'Bronze lion statue'
  default[num_inference_steps]: 12
  default[guidance_scale]: 7.5
=== trellis2_texture.json ===
  name: TRELLIS.2 Texture 2.6B
  architecture: trellis2_texture
  image_prompt_types_allowed: None
  top_keys: ['batch_size', 'custom_settings', 'guidance_scale', 'model', 'model_mode', 'num_inference_steps', 'prompt']
  default[prompt]: 'Bronze lion statue'
  default[num_inference_steps]: 12
  default[guidance_scale]: 1.0
=== triposg.json ===
  name: TripoSG 1.5B
  architecture: triposg
  image_prompt_types_allowed: None
  top_keys: ['batch_size', 'custom_settings', 'guidance_scale', 'image_mode', 'model', 'num_inference_steps', 'prompt', 'seed', 'video_prompt_type']
  default[prompt]: 'red toy robot'
  default[num_inference_steps]: 50
  default[guidance_scale]: 7.0
  default[seed]: 42
=== triposplat.json ===
  name: TripoSplat Image to Gaussian Splats
  architecture: triposplat
  image_prompt_types_allowed: None
  top_keys: ['batch_size', 'custom_settings', 'flow_shift', 'guidance_scale', 'image_mode', 'model', 'num_inference_steps', 'prompt', 'seed', 'video_prompt_type']
  default[prompt]: 'Toy pirate ship'
  default[num_inference_steps]: 20
  default[guidance_scale]: 3.0
  default[seed]: 42
=== triposplat_idol.json ===
  name: Speridlabs Idol
  architecture: triposplat
  image_prompt_types_allowed: None
  top_keys: ['batch_size', 'custom_settings', 'flow_shift', 'guidance_scale', 'image_mode', 'model', 'model_mode', 'num_inference_steps', 'prompt', 'seed', 'video_prompt_type']
  default[prompt]: 'Axolotl figurine'
  default[num_inference_steps]: 50
  default[guidance_scale]: 4.0
  default[seed]: 42
=== worldmirror_2.json ===
  name: WorldMirror 2.0 1.2B
  architecture: worldmirror_2
  image_prompt_types_allowed: None
  top_keys: ['batch_size', 'custom_settings', 'image_mode', 'model', 'model_mode', 'prompt', 'video_prompt_type']
  default[prompt]: 'garden statue'
```

### 探測 2：雙邊倉儲零修改檢核原文
```text
=== wangp-3d-plus ===
 M plugin.py
 M plugin_app/controller/studio_controller.py
 M plugin_app/frontend/static/asset_viewer_bridge.js
 M plugin_app/frontend/static/viewer.html
 M plugin_app/frontend/tab_panels.py
 M plugin_app/frontend/wangp_tab.py
 M plugin_app/job_orchestrator/gpu_mutex.py
 M plugin_app/job_orchestrator/orchestrator.py
 M plugin_info.json
 M tests/test_browser_viewer_e2e.py
 M tests/test_frontend_and_plugin.py
 M tests/test_gpu_mutex.py
 M tests/test_orchestrator.py
?? docs/reports/FIX_GENERATING_STUCK_REPORT.md
?? docs/reports/PHASE_7B_WAN2GP_MOUNT_REPORT.md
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
```
（雙邊倉儲與稽核前狀態 100% 一致，未修改任何程式碼與外部檔案。）
