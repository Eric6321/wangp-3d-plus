"""Thin Gradio UI tab and standalone FastAPI+Gradio launcher for WanGP 3D Asset Studio."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI
import gradio as gr
import uvicorn

from plugin_app.controller import StudioController, create_studio_router
from plugin_app.core_schemas import (
    AssetCategory,
    AssetManifest,
    PipelineStage,
)

from .tab_panels import (
    build_left_controls,
    build_right_viewer_and_gallery,
    render_viewer_iframe,
)
from .tab_state_sync import (
    build_lod_views,
    build_stage_configs_from_form,
    compute_asset_visual_signature,
    extract_form_values_from_manifest,
    format_manual_edit_guidance,
    load_concept_preview_image,
    resolve_viewer_version,
    strip_ansi_codes,
    validate_stage1_form,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"


def _gr_skip():
    skip_fn = getattr(gr, "skip", None)
    return skip_fn() if callable(skip_fn) else gr.update()


def _format_status(manifest: AssetManifest) -> str:
    base = f"asset_id={manifest.asset_id} | status={manifest.status.value} | last_valid={manifest.last_valid_status.value}"
    if manifest.last_error is not None:
        return f"{base}\nERROR [{manifest.last_error.error_code}]: {manifest.last_error.message}"
    return base


def build_studio_tab(
    controller: StudioController,
    api_base_url: str = "",
) -> dict[str, Any]:
    """組裝原生 Gradio 3D Asset Studio 分頁，所有事件一律委派給 StudioController。"""
    default_pub = (
        str(controller.env_cfg.paths.default_publish_target)
        if controller.env_cfg.paths.default_publish_target
        else ""
    )

    with gr.Row():
        with gr.Column(scale=5):
            left = build_left_controls(default_pub)
        with gr.Column(scale=7):
            right = build_right_viewer_and_gallery(api_base_url)

    components: dict[str, Any] = {**left, **right}
    visual_sig_state = gr.State(value="")
    components["visual_sig_state"] = visual_sig_state

    form_components = [
        components["asset_name"],
        components["category"],
        components["s1_mode"],
        components["s1_external_path"],
        components["s1_model"],
        components["s1_prompt"],
        components["s1_ref_image"],
        components["s1_enable_pbr_paint"],
        components["s1_use_deepy"],
        components["s1_auto_concept_t2i"],
        components["s1_concept_prompt"],
        components["s1_seed"],
        components["s2_target_faces"],
        components["s2_budget_tris"],
        components["s2_engine"],
        components["s2_tex_size"],
        components["s2_use_optix"],
        components["s3_enabled"],
        components["s3_seed"],
        components["s4b_distances"],
        components["s4b_lod_threshold"],
        components["s4b_disable_lod_export"],
    ]
    no_form_updates = tuple(gr.update() for _ in form_components)

    def on_refresh_jobs():
        try:
            summaries = controller.list_jobs()
            choices = [s.asset_id for s in summaries]
            return gr.update(choices=choices, value=choices[0] if choices else None)
        except Exception:
            return gr.update()

    def on_category_change(cat_str: str):
        try:
            preset = controller.get_preset(AssetCategory(cat_str))
            dist_str = ",".join(str(d) for d in preset.stage4b.distances_m)
            return (
                preset.stage2.target_faces,
                preset.stage2.budget_max_triangles,
                preset.stage2.remesh_engine.value,
                preset.stage2.texture_size,
                preset.stage2.use_optix,
                preset.stage3.enabled,
                preset.stage3.seed,
                dist_str,
                preset.stage4b.mesh_lod_threshold,
                preset.stage4b.disable_lod_for_export,
            )
        except Exception:
            return tuple(gr.update() for _ in range(10))

    def on_select_job(asset_id: Optional[str]):
        if not asset_id:
            return ("尚未選擇任務", render_viewer_iframe("", "baked", api_base_url), [], [], "", None, "", *no_form_updates)
        try:
            m = controller.get_job(asset_id)
            gallery, table = build_lod_views(controller.resolve_asset_file, m)
            ver = resolve_viewer_version(m)
            sig = compute_asset_visual_signature(m)
            cb = str(int(m.updated_at.timestamp())) if m.updated_at else ""
            return (
                _format_status(m),
                render_viewer_iframe(m.asset_id, ver, api_base_url, cache_bust=cb),
                gallery,
                table,
                strip_ansi_codes(controller.get_logs_text(m.asset_id)),
                load_concept_preview_image(controller.resolve_asset_file, m),
                sig,
                *extract_form_values_from_manifest(m),
            )
        except Exception as exc:
            return (f"讀取失敗: {exc}", render_viewer_iframe("", "baked", api_base_url), [], [], "", None, "", *no_form_updates)

    def on_deepy_plan(cur_name: str, prompt_text: str, seed_val: float):
        if not (prompt_text and prompt_text.strip()):
            return (gr.update(),) * 16 + ("請先在「自然語言描述 / WanGP Prompt」輸入一句想要生成的 3D 資產描述",)
        try:
            plan = controller.plan_prompt_with_deepy(prompt_text.strip(), seed=max(0, int(seed_val or 42)))
            preset = controller.get_preset(plan.category)
            dist_str = ",".join(str(d) for d in preset.stage4b.distances_m)
            filled_name = cur_name.strip() if (cur_name and cur_name.strip()) else plan.asset_name
            return (
                filled_name,
                plan.category.value,
                "wangp_generate",
                plan.recommended_generator_model,
                plan.optimized_3d_prompt,
                plan.concept_image_prompt,
                preset.stage2.target_faces,
                preset.stage2.budget_max_triangles,
                preset.stage2.remesh_engine.value,
                preset.stage2.texture_size,
                preset.stage2.use_optix,
                plan.rig_enabled,
                preset.stage3.seed,
                dist_str,
                preset.stage4b.mesh_lod_threshold,
                preset.stage4b.disable_lod_for_export,
                f"[Deepy 智慧解析完成] {plan.rationale}",
            )
        except Exception as exc:
            return (gr.update(),) * 16 + (f"Deepy 智慧解析失敗：{exc}",)

    def on_create_and_run(
        name: str,
        cat_str: str,
        s1_mode: str,
        s1_ext: str,
        s1_model: str,
        s1_prompt: str,
        s1_ref_image: Optional[str],
        s1_pbr_paint: bool,
        s1_use_deepy: bool,
        s1_auto_t2i: bool,
        s1_concept_prompt: str,
        s1_seed: float,
        s2_faces: float,
        s2_budget: float,
        s2_engine: str,
        s2_tex: int,
        s2_optix: bool,
        s3_en: bool,
        s3_seed: float,
        s4b_dist: str,
        s4b_thresh: float,
        s4b_no_lod: bool,
    ):
        err = validate_stage1_form(
            s1_mode=s1_mode,
            s1_ext=s1_ext,
            s1_model=s1_model,
            s1_prompt=s1_prompt,
            s1_ref_image=s1_ref_image,
            s1_auto_concept_t2i=s1_auto_t2i,
            s1_concept_prompt=s1_concept_prompt,
        )
        if err:
            return gr.update(), err, gr.update(), f"[Validation] {err}", gr.update()
        try:
            category = AssetCategory(cat_str)
            preset = controller.get_preset(category)
            s1, s2, s3, s4b = build_stage_configs_from_form(
                preset=preset,
                s1_mode=s1_mode,
                s1_ext=s1_ext,
                s1_model=s1_model,
                s1_prompt=s1_prompt,
                s1_ref_image=s1_ref_image,
                s1_pbr_paint=s1_pbr_paint,
                s1_use_deepy=s1_use_deepy,
                s1_auto_t2i=s1_auto_t2i,
                s1_concept_prompt=s1_concept_prompt,
                s1_seed=s1_seed,
                s2_faces=s2_faces,
                s2_budget=s2_budget,
                s2_engine=s2_engine,
                s2_tex=s2_tex,
                s2_optix=s2_optix,
                s3_en=s3_en,
                s3_seed=s3_seed,
                s4b_dist=s4b_dist,
                s4b_thresh=s4b_thresh,
                s4b_no_lod=s4b_no_lod,
            )
            m = controller.create_job(name=name or "Untitled", category=category, s1=s1, s2=s2, s3=s3, s4b=s4b)
            controller.run_job_async(m.asset_id, PipelineStage.STAGE1_GENERATE)
            choices = [s.asset_id for s in controller.list_jobs()]
            return (
                gr.update(choices=choices, value=m.asset_id),
                _format_status(m),
                render_viewer_iframe(m.asset_id, "raw", api_base_url),
                strip_ansi_codes(controller.get_logs_text(m.asset_id)),
                compute_asset_visual_signature(m),
            )
        except Exception as exc:
            return gr.update(), f"建立任務失敗：{exc}", gr.update(), f"[Error] {exc}", gr.update()

    def on_resume(
        asset_id: Optional[str],
        stage_str: str,
        _name: str,
        cat_str: str,
        s1_mode: str,
        s1_ext: str,
        s1_model: str,
        s1_prompt: str,
        s1_ref_image: Optional[str],
        s1_pbr_paint: bool,
        s1_use_deepy: bool,
        s1_auto_t2i: bool,
        s1_concept_prompt: str,
        s1_seed: float,
        s2_faces: float,
        s2_budget: float,
        s2_engine: str,
        s2_tex: int,
        s2_optix: bool,
        s3_en: bool,
        s3_seed: float,
        s4b_dist: str,
        s4b_thresh: float,
        s4b_no_lod: bool,
    ):
        if not asset_id:
            return "請先選擇資產"
        try:
            existing = controller.get_job(asset_id)
            preset = controller.get_preset(AssetCategory(cat_str or existing.category.value))
            s1, s2, s3, s4b = build_stage_configs_from_form(
                preset=preset,
                s1_mode=s1_mode,
                s1_ext=s1_ext,
                s1_model=s1_model,
                s1_prompt=s1_prompt,
                s1_ref_image=s1_ref_image,
                s1_pbr_paint=s1_pbr_paint,
                s1_use_deepy=s1_use_deepy,
                s1_auto_t2i=s1_auto_t2i,
                s1_concept_prompt=s1_concept_prompt,
                s1_seed=s1_seed,
                s2_faces=s2_faces,
                s2_budget=s2_budget,
                s2_engine=s2_engine,
                s2_tex=s2_tex,
                s2_optix=s2_optix,
                s3_en=s3_en,
                s3_seed=s3_seed,
                s4b_dist=s4b_dist,
                s4b_thresh=s4b_thresh,
                s4b_no_lod=s4b_no_lod,
                existing=existing,
            )
            controller.update_job_configs(
                asset_id,
                stage1_config=s1,
                stage2_config=s2,
                stage3_config=s3,
                stage4b_config=s4b,
            )
            accepted = controller.run_job_async(asset_id, PipelineStage(stage_str))
            return f"已更新設定並送出續跑請求 ({stage_str}): accepted={accepted}"
        except Exception as exc:
            return f"續跑失敗：{exc}"

    def on_cancel(asset_id: Optional[str]):
        if not asset_id:
            return "請先選擇資產"
        try:
            ok = controller.cancel_job(asset_id)
            return f"取消訊號已送出: cancelled={ok}"
        except Exception as exc:
            return f"取消失敗：{exc}"

    def on_manual_open(asset_id: Optional[str]):
        if not asset_id:
            return "請先選擇資產"
        try:
            info = controller.open_manual_edit(asset_id)
            return format_manual_edit_guidance(info)
        except Exception as exc:
            return f"無法啟動 Blender 精修：{exc}"

    def on_manual_sync(asset_id: Optional[str]):
        if not asset_id:
            return "請先選擇資產"
        try:
            m = controller.sync_manual_edit(asset_id)
            return _format_status(m)
        except Exception as exc:
            return f"同步精修檔失敗：{exc}"

    def on_publish(asset_id: Optional[str], target_dir: str, rel_subdir: str):
        if not asset_id:
            return "請先選擇資產"
        try:
            m = controller.publish_job(
                asset_id=asset_id,
                target_project_dir=Path(target_dir.strip()) if (target_dir and target_dir.strip()) else None,
                relative_subdir=(rel_subdir or "assets/generated").strip(),
            )
            return _format_status(m)
        except Exception as exc:
            return f"發佈失敗：{exc}"

    components["btn_refresh_jobs"].click(on_refresh_jobs, outputs=[components["job_selector"]])
    components["category"].change(
        on_category_change,
        inputs=[components["category"]],
        outputs=[
            components["s2_target_faces"],
            components["s2_budget_tris"],
            components["s2_engine"],
            components["s2_tex_size"],
            components["s2_use_optix"],
            components["s3_enabled"],
            components["s3_seed"],
            components["s4b_distances"],
            components["s4b_lod_threshold"],
            components["s4b_disable_lod_export"],
        ],
    )
    select_outputs = [
        components["status_box"],
        components["viewer_html"],
        components["lod_gallery"],
        components["lod_table"],
        components["log_console"],
        components["s1_concept_preview"],
        visual_sig_state,
        *form_components,
    ]
    components["job_selector"].change(on_select_job, inputs=[components["job_selector"]], outputs=select_outputs)
    components["btn_refresh_status"].click(on_select_job, inputs=[components["job_selector"]], outputs=select_outputs)
    components["btn_deepy_plan"].click(
        on_deepy_plan,
        inputs=[components["asset_name"], components["s1_prompt"], components["s1_seed"]],
        outputs=[
            components["asset_name"],
            components["category"],
            components["s1_mode"],
            components["s1_model"],
            components["s1_prompt"],
            components["s1_concept_prompt"],
            components["s2_target_faces"],
            components["s2_budget_tris"],
            components["s2_engine"],
            components["s2_tex_size"],
            components["s2_use_optix"],
            components["s3_enabled"],
            components["s3_seed"],
            components["s4b_distances"],
            components["s4b_lod_threshold"],
            components["s4b_disable_lod_export"],
            components["status_box"],
        ],
    )

    def on_switch_viewer_version(asset_id: Optional[str], target_ver: str):
        if not asset_id:
            return render_viewer_iframe("", target_ver, api_base_url), "請先選擇資產"
        try:
            m = controller.get_job(asset_id)
        except Exception as exc:
            return _gr_skip(), f"讀取資產失敗：{exc}"
        cb = str(int(m.updated_at.timestamp())) if m.updated_at else ""
        if target_ver == "baked" and not m.artifacts.lowpoly_baked_glb:
            msg = (
                f"尚無烘焙低模（目前狀態：{m.status.value}），請待 Stage 2 完成後再檢視。"
                "目前檢視器維持顯示原始高模 (raw)。"
            )
            return render_viewer_iframe(m.asset_id, "raw", api_base_url, cache_bust=cb), msg
        if target_ver == "rigged" and not m.artifacts.rigged_final_glb:
            fallback_ver = "baked" if m.artifacts.lowpoly_baked_glb else "raw"
            msg = (
                f"尚無最終綁定模型（目前狀態：{m.status.value}），請待 Stage 3 完成後再檢視。"
                f"目前檢視器維持顯示 {fallback_ver}。"
            )
            return render_viewer_iframe(m.asset_id, fallback_ver, api_base_url, cache_bust=cb), msg
        return (
            render_viewer_iframe(m.asset_id, target_ver, api_base_url, cache_bust=cb),
            _format_status(m),
        )

    components["btn_ver_raw"].click(
        lambda aid: on_switch_viewer_version(aid, "raw"),
        inputs=[components["job_selector"]],
        outputs=[components["viewer_html"], components["status_box"]],
    )
    components["btn_ver_baked"].click(
        lambda aid: on_switch_viewer_version(aid, "baked"),
        inputs=[components["job_selector"]],
        outputs=[components["viewer_html"], components["status_box"]],
    )
    components["btn_ver_rigged"].click(
        lambda aid: on_switch_viewer_version(aid, "rigged"),
        inputs=[components["job_selector"]],
        outputs=[components["viewer_html"], components["status_box"]],
    )
    components["on_switch_viewer_version"] = on_switch_viewer_version

    components["btn_create_run"].click(
        on_create_and_run,
        inputs=form_components,
        outputs=[
            components["job_selector"],
            components["status_box"],
            components["viewer_html"],
            components["log_console"],
            visual_sig_state,
        ],
    )
    components["btn_resume"].click(
        on_resume,
        inputs=[components["job_selector"], components["resume_stage"], *form_components],
        outputs=[components["status_box"]],
    )
    components["btn_cancel"].click(
        on_cancel,
        inputs=[components["job_selector"]],
        outputs=[components["status_box"]],
    )
    components["btn_manual_open"].click(
        on_manual_open,
        inputs=[components["job_selector"]],
        outputs=[components["status_box"]],
    )
    components["btn_manual_sync"].click(
        on_manual_sync,
        inputs=[components["job_selector"]],
        outputs=[components["status_box"]],
    )
    components["btn_publish"].click(
        on_publish,
        inputs=[
            components["job_selector"],
            components["publish_target"],
            components["publish_subdir"],
        ],
        outputs=[components["status_box"]],
    )

    def on_poll_status(asset_id: Optional[str], last_sig: str):
        if not asset_id:
            return (_gr_skip(),) * 8
        try:
            m = controller.get_job(asset_id)
        except Exception:
            return (_gr_skip(),) * 8
        status_text = _format_status(m)
        logs_text = strip_ansi_codes(controller.get_logs_text(m.asset_id))
        cur_sig = compute_asset_visual_signature(m)
        if cur_sig == (last_sig or ""):
            return (
                _gr_skip(),
                logs_text,
                _gr_skip(),
                _gr_skip(),
                _gr_skip(),
                _gr_skip(),
                _gr_skip(),
                last_sig,
            )

        gallery, table = build_lod_views(controller.resolve_asset_file, m)
        ver = resolve_viewer_version(m)
        cb = str(int(m.updated_at.timestamp())) if m.updated_at else ""
        concept_img = load_concept_preview_image(controller.resolve_asset_file, m)
        concept_prompt_txt = m.stage1_config.concept_prompt or ""
        return (
            status_text,
            logs_text,
            concept_img,
            concept_prompt_txt,
            gallery,
            table,
            render_viewer_iframe(m.asset_id, ver, api_base_url, cache_bust=cb),
            cur_sig,
        )

    poll_timer = gr.Timer(value=2.0, active=True)
    poll_timer.tick(
        on_poll_status,
        inputs=[components["job_selector"], visual_sig_state],
        outputs=[
            components["status_box"],
            components["log_console"],
            components["s1_concept_preview"],
            components["s1_concept_prompt"],
            components["lod_gallery"],
            components["lod_table"],
            components["viewer_html"],
            visual_sig_state,
        ],
    )
    components["poll_timer"] = poll_timer
    components["on_poll_status"] = on_poll_status

    return components


def create_standalone_app(controller: StudioController) -> FastAPI:
    """建立獨立除錯用 FastAPI 應用，同源掛載 /studio API 與根路徑 Gradio 介面。"""
    app = FastAPI(title="WanGP 3D Asset Studio")
    app.include_router(create_studio_router(controller, STATIC_DIR))

    with gr.Blocks(title="WanGP 3D Asset Studio") as demo:
        gr.Markdown("# WanGP 3D Asset Studio")
        build_studio_tab(controller, api_base_url="")

    return gr.mount_gradio_app(app, demo, path="/")


def launch_standalone(
    host: str = "127.0.0.1",
    port: int = 7865,
    runtime_env_path: Optional[Path] = None,
    presets_path: Optional[Path] = None,
) -> None:
    repo_root = Path(__file__).resolve().parents[2]
    default_env = repo_root / "configs" / "runtime_env.yaml"
    if not default_env.is_file():
        default_env = repo_root / "configs" / "runtime_env.example.yaml"
    env_path = runtime_env_path or default_env
    pre_path = presets_path or (repo_root / "configs" / "presets.yaml")

    controller = StudioController.from_config_files(env_path, pre_path)
    app = create_standalone_app(controller)
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    launch_standalone()
