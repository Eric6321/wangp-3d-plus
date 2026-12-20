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
    RemeshEngine,
    Stage1Config,
    Stage2Config,
    Stage3Config,
    Stage4BConfig,
)

from .tab_panels import (
    build_left_controls,
    build_right_viewer_and_gallery,
    render_viewer_iframe,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"


def _parse_distances(raw: str) -> list[float]:
    return [float(part.strip()) for part in raw.split(",") if part.strip()]


def _extract_lod_views(
    controller: StudioController,
    manifest: AssetManifest,
) -> tuple[list[tuple[str, str]], list[list[Any]]]:
    report = manifest.reports.gate3_godot_lod
    if report is None:
        return [], []
    gallery_items: list[tuple[str, str]] = []
    table_rows: list[list[Any]] = []
    gate_label = "PASS" if report.gate_passed else "FAIL"
    for snap in report.snapshots:
        for rel, kind in (
            (snap.shaded_png_rel, "Shaded"),
            (snap.wireframe_png_rel, "Wireframe"),
        ):
            try:
                abs_path = controller.resolve_asset_file(manifest.asset_id, rel)
                gallery_items.append((str(abs_path), f"{snap.distance_m}m {kind}"))
            except (PermissionError, FileNotFoundError):
                pass
        table_rows.append(
            [
                snap.distance_m,
                snap.rendered_triangles,
                f"{snap.reduction_ratio * 100:.1f}%",
                gate_label,
            ]
        )
    return gallery_items, table_rows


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

    def on_refresh_jobs():
        summaries = controller.list_jobs()
        choices = [s.asset_id for s in summaries]
        return gr.update(choices=choices, value=choices[0] if choices else None)

    def on_category_change(cat_str: str):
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

    def on_select_job(asset_id: Optional[str]):
        if not asset_id:
            return ("尚未選擇任務", render_viewer_iframe("", "baked", api_base_url), [], [], "")
        try:
            m = controller.get_job(asset_id)
        except Exception as exc:
            return (f"讀取失敗: {exc}", render_viewer_iframe("", "baked", api_base_url), [], [], "")
        gallery, table = _extract_lod_views(controller, m)
        ver = "rigged" if m.artifacts.rigged_final_glb else ("baked" if m.artifacts.lowpoly_baked_glb else "raw")
        return (
            _format_status(m),
            render_viewer_iframe(m.asset_id, ver, api_base_url),
            gallery,
            table,
            controller.get_logs_text(m.asset_id),
        )

    def on_create_and_run(
        name: str,
        cat_str: str,
        s1_mode: str,
        s1_ext: str,
        s1_prompt: str,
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
        category = AssetCategory(cat_str)
        preset = controller.get_preset(category)
        s1 = Stage1Config(
            mode=s1_mode,  # type: ignore[arg-type]
            prompt=s1_prompt or None,
            seed=int(s1_seed),
            external_source_path=Path(s1_ext) if s1_ext else None,
        )
        s2 = preset.stage2.model_copy(
            update={
                "target_faces": int(s2_faces),
                "budget_max_triangles": int(s2_budget),
                "remesh_engine": RemeshEngine(s2_engine),
                "texture_size": int(s2_tex),
                "use_optix": bool(s2_optix),
            }
        )
        s3 = preset.stage3.model_copy(update={"enabled": bool(s3_en), "seed": int(s3_seed)})
        s4b = preset.stage4b.model_copy(
            update={
                "distances_m": _parse_distances(s4b_dist),
                "mesh_lod_threshold": float(s4b_thresh),
                "disable_lod_for_export": bool(s4b_no_lod),
            }
        )
        m = controller.create_job(name=name or "Untitled", category=category, s1=s1, s2=s2, s3=s3, s4b=s4b)
        controller.run_job_async(m.asset_id, PipelineStage.STAGE1_GENERATE)
        choices = [s.asset_id for s in controller.list_jobs()]
        return (
            gr.update(choices=choices, value=m.asset_id),
            _format_status(m),
            render_viewer_iframe(m.asset_id, "raw", api_base_url),
            controller.get_logs_text(m.asset_id),
        )

    def on_resume(asset_id: Optional[str], stage_str: str):
        if not asset_id:
            return "請先選擇資產"
        accepted = controller.run_job_async(asset_id, PipelineStage(stage_str))
        return f"已送出續跑請求 ({stage_str}): accepted={accepted}"

    def on_cancel(asset_id: Optional[str]):
        if not asset_id:
            return "請先選擇資產"
        ok = controller.cancel_job(asset_id)
        return f"取消訊號已送出: cancelled={ok}"

    def on_manual_open(asset_id: Optional[str]):
        if not asset_id:
            return "請先選擇資產"
        info = controller.open_manual_edit(asset_id)
        return f"已啟動 Blender GUI (PID={info['pid']}, status={info['status']})"

    def on_manual_sync(asset_id: Optional[str]):
        if not asset_id:
            return "請先選擇資產"
        m = controller.sync_manual_edit(asset_id)
        return _format_status(m)

    def on_publish(asset_id: Optional[str], target_dir: str, rel_subdir: str):
        if not asset_id:
            return "請先選擇資產"
        m = controller.publish_job(
            asset_id=asset_id,
            target_project_dir=Path(target_dir) if target_dir else None,
            relative_subdir=rel_subdir or "assets/generated",
        )
        return _format_status(m)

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
    ]
    components["job_selector"].change(on_select_job, inputs=[components["job_selector"]], outputs=select_outputs)
    components["btn_refresh_status"].click(on_select_job, inputs=[components["job_selector"]], outputs=select_outputs)

    components["btn_ver_raw"].click(
        lambda aid: render_viewer_iframe(aid or "", "raw", api_base_url),
        inputs=[components["job_selector"]],
        outputs=[components["viewer_html"]],
    )
    components["btn_ver_baked"].click(
        lambda aid: render_viewer_iframe(aid or "", "baked", api_base_url),
        inputs=[components["job_selector"]],
        outputs=[components["viewer_html"]],
    )
    components["btn_ver_rigged"].click(
        lambda aid: render_viewer_iframe(aid or "", "rigged", api_base_url),
        inputs=[components["job_selector"]],
        outputs=[components["viewer_html"]],
    )

    components["btn_create_run"].click(
        on_create_and_run,
        inputs=[
            components["asset_name"],
            components["category"],
            components["s1_mode"],
            components["s1_external_path"],
            components["s1_prompt"],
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
        ],
        outputs=[
            components["job_selector"],
            components["status_box"],
            components["viewer_html"],
            components["log_console"],
        ],
    )
    components["btn_resume"].click(
        on_resume,
        inputs=[components["job_selector"], components["resume_stage"]],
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
