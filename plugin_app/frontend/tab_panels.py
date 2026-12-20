"""Gradio layout builders for left control console and right inspection/gallery panels."""
from __future__ import annotations

from typing import Any

import gradio as gr

from plugin_app.core_schemas import AssetCategory, PipelineStage, RemeshEngine


def render_viewer_iframe(
    asset_id: str,
    version: str = "baked",
    api_base_url: str = "",
    cache_bust: str = "",
) -> str:
    """Build iframe HTML pointing to the Three.js viewer served by /studio/static/viewer.html."""
    base = api_base_url.rstrip("/")
    if asset_id:
        cb = f"&v={cache_bust}" if cache_bust else ""
        query = f"?asset_id={asset_id}&version={version}{cb}"
    else:
        query = ""
    src = f"{base}/studio/static/viewer.html{query}"
    return (
        f'<iframe src="{src}" title="WanGP 3D Asset Viewer" '
        'style="width:100%;height:540px;border:1px solid #2a3648;border-radius:8px;background:#0f141c;">'
        "</iframe>"
    )


def build_left_controls(default_publish_target: str) -> dict[str, Any]:
    """Build left-side workflow control widgets (zero business logic)."""
    c: dict[str, Any] = {}
    gr.Markdown("### 資產與產線控制台")

    with gr.Row():
        c["job_selector"] = gr.Dropdown(
            label="歷史資產清單",
            choices=[],
            value=None,
            interactive=True,
            scale=3,
        )
        c["btn_refresh_jobs"] = gr.Button("重新整理", scale=1)

    with gr.Row():
        c["asset_name"] = gr.Textbox(label="資產名稱", placeholder="例如：Vampire Knight")
        c["category"] = gr.Dropdown(
            label="資產分類預設",
            choices=[cat.value for cat in AssetCategory],
            value=AssetCategory.PROP.value,
        )

    with gr.Accordion("Stage 1：高模來源", open=True):
        c["s1_mode"] = gr.Radio(
            label="輸入模式",
            choices=["external_import", "wangp_generate"],
            value="external_import",
        )
        c["s1_external_path"] = gr.Textbox(
            label="外部高模 .glb 路徑",
            placeholder="例如：E:/blender_plugin/lowpoly_remesher/assets_raw/...",
        )
        with gr.Row():
            c["s1_prompt"] = gr.Textbox(
                label="自然語言描述 / WanGP Prompt",
                placeholder="例如：一台白色 Honda Civic EK9 賽車 或 中世紀吸血鬼騎士",
                scale=3,
            )
            c["btn_deepy_plan"] = gr.Button("Deepy 智慧解析", variant="secondary", scale=1)
        c["s1_model"] = gr.Dropdown(
            label="WanGP 3D 生成模型",
            choices=["hunyuan3d_21_shape", "trellis2_shape", "pixal3d", "qwen35_glb_coder"],
            value="hunyuan3d_21_shape",
        )
        with gr.Row():
            c["s1_use_deepy"] = gr.Checkbox(label="啟用 Deepy 智慧規劃", value=True)
            c["s1_auto_concept_t2i"] = gr.Checkbox(label="缺圖自動生白底概念圖 (8-step)", value=True)
            c["s1_enable_pbr_paint"] = gr.Checkbox(label="圖生 3D 自動 PBR 上色", value=True)
        c["s1_concept_prompt"] = gr.Textbox(
            label="2D 白底概念圖 Prompt（由 Deepy 自動產生，可微調）",
            lines=2,
            placeholder="留空時於執行階段由 Deepy 自動補齊",
        )
        with gr.Row():
            c["s1_ref_image"] = gr.Image(
                label="手動參考圖（選填；留空將自動生概念圖）",
                type="filepath",
            )
            c["s1_concept_preview"] = gr.Image(
                label="自動生成的白底概念圖預覽",
                type="pil",
                interactive=False,
                height=180,
            )
        c["s1_seed"] = gr.Number(label="Stage 1 Seed", value=-1, precision=0)

    with gr.Accordion("Stage 2：Blender 4.2.1 重拓撲與烘焙", open=False):
        with gr.Row():
            c["s2_target_faces"] = gr.Number(label="目標四邊形面數", value=2500, precision=0)
            c["s2_budget_tris"] = gr.Number(label="Gate 1 三角面預算上限", value=5500, precision=0)
        with gr.Row():
            c["s2_engine"] = gr.Dropdown(
                label="重拓撲引擎",
                choices=[e.value for e in RemeshEngine],
                value=RemeshEngine.REQUAD.value,
            )
            c["s2_tex_size"] = gr.Dropdown(
                label="烘焙貼圖解析度",
                choices=[1024, 2048, 4096],
                value=1024,
            )
        c["s2_use_optix"] = gr.Checkbox(label="啟用 OPTIX GPU 加速", value=True)

    with gr.Accordion("Stage 3：UniRig 自動綁定與 Blender 精修", open=False):
        with gr.Row():
            c["s3_enabled"] = gr.Checkbox(label="啟用自動骨架與權重綁定", value=False)
            c["s3_seed"] = gr.Number(label="Stage 3 Seed", value=42, precision=0)
        with gr.Row():
            c["btn_manual_open"] = gr.Button("在 Blender 精修")
            c["btn_manual_sync"] = gr.Button("同步精修檔")

    with gr.Accordion("Stage 4B：Godot 4 實機 LOD 驗收與發佈", open=False):
        c["s4b_distances"] = gr.Textbox(label="測試距離（公尺，逗號分隔）", value="2.0,12.0,35.0")
        with gr.Row():
            c["s4b_lod_threshold"] = gr.Number(label="mesh_lod_threshold", value=1.0)
            c["s4b_disable_lod_export"] = gr.Checkbox(label="發佈時停用自動 LOD", value=False)
        c["publish_target"] = gr.Textbox(label="目標遊戲專案路徑", value=default_publish_target)
        c["publish_subdir"] = gr.Textbox(label="相對子目錄", value="assets/generated")
        c["btn_publish"] = gr.Button("單鍵發佈至遊戲專案", variant="primary")

    with gr.Row():
        c["resume_stage"] = gr.Dropdown(
            label="續跑起始階段",
            choices=[s.value for s in PipelineStage],
            value=PipelineStage.STAGE1_GENERATE.value,
        )
    with gr.Row():
        c["btn_create_run"] = gr.Button("建立並執行", variant="primary")
        c["btn_resume"] = gr.Button("從指定階段續跑")
        c["btn_cancel"] = gr.Button("取消任務", variant="stop")
        c["btn_refresh_status"] = gr.Button("刷新狀態")

    return c


def build_right_viewer_and_gallery(api_base_url: str = "") -> dict[str, Any]:
    """Build right-side Three.js viewer iframe, Godot LOD gallery/table, and log console."""
    c: dict[str, Any] = {}
    c["status_box"] = gr.Textbox(label="目前任務狀態與錯誤摘要", interactive=False, lines=2)

    with gr.Row():
        c["btn_ver_raw"] = gr.Button("檢視原始高模 (raw)")
        c["btn_ver_baked"] = gr.Button("檢視烘焙低模 (baked)")
        c["btn_ver_rigged"] = gr.Button("檢視最終綁定 (rigged)")

    c["viewer_html"] = gr.HTML(value=render_viewer_iframe("", "baked", api_base_url))

    gr.Markdown("### Godot 4 實機 LOD 驗收畫廊與遙測表")
    c["lod_gallery"] = gr.Gallery(
        label="6 張實機 Forward+ 著色 / 線框截圖",
        columns=3,
        rows=2,
        height=320,
    )
    c["lod_table"] = gr.Dataframe(
        headers=["距離 (m)", "實機繪製面數", "降面率", "Gate 3 狀態"],
        datatype=["str", "str", "str", "str"],
        interactive=False,
        label="Godot 4 RenderingServer LOD 遙測對照表",
    )

    c["log_console"] = gr.Textbox(
        label="即時執行日誌",
        lines=12,
        max_lines=20,
        interactive=False,
    )
    return c
