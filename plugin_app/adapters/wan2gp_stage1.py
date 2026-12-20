"""Two-stage Wan2GP Stage 1 pipeline: Deepy plan -> 8-step T2I concept -> I23D + PBR paint."""
from __future__ import annotations

from pathlib import Path
import shutil
import threading
from typing import Any, Callable, Optional, Sequence

from plugin_app.core_schemas import Stage1Config

from .base import LogCallback
from .deepy_planner import DeepyPromptPlanner

# Verified against D:/pinokio/api/wan.git/app/defaults/z_image.json & ckpts/ZImageTurbo_quanto_bf16_int8.safetensors
DEFAULT_CONCEPT_T2I_MODEL = "z_image"

_MODEL_ALIASES: dict[str, str] = {
    "hunyuan3d_v2": "hunyuan3d_21_shape",
    "hunyuan3d_21": "hunyuan3d_21_shape",
}

_IMAGE_REF_REQUIRED_MODELS: frozenset[str] = frozenset(
    {"hunyuan3d_21_shape", "hunyuan3d_21_paint", "pixal3d", "pixal3d_mv_shape", "hi3d", "trellis2_shape"}
)

# Verified against Wan2GP postprocessing/*/texturer.py METHOD constants
_PBR_PAINT_UPSAMPLERS: dict[str, str] = {
    "hunyuan3d_21_shape": "hunyuan3d_paint",
    "pixal3d": "supratex",
    "pixal3d_mv_shape": "supratex",
    "trellis2_shape": "trellis2_texture",
}

_IMAGE_EXTENSIONS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp"})

SubmitTaskFn = Callable[[dict[str, Any]], Any]


def resolve_generator_model(raw_model: Optional[str]) -> str:
    name = (raw_model or "hunyuan3d_21_shape").strip()
    return _MODEL_ALIASES.get(name, name)


def select_generated_image(generated_files: Sequence[str]) -> Optional[Path]:
    """Select the final generated 2D concept image from Wan2GP generated_files."""
    img_candidates = [Path(f) for f in generated_files if Path(f).suffix.lower() in _IMAGE_EXTENSIONS]
    return img_candidates[-1] if img_candidates else None


def select_generated_glb(generated_files: Sequence[str]) -> Path:
    """Pick the final .glb artifact from Wan2GP generated_files; reject non-GLB outputs."""
    glb_candidates = [Path(f) for f in generated_files if Path(f).suffix.lower() == ".glb"]
    if not glb_candidates:
        names = [Path(f).name for f in generated_files]
        raise RuntimeError(
            f"Wan2GP 未產出 .glb 模型檔案（實際收到: {names}）；"
            "若使用點雲／Gaussian Splat 模型（如 triposplat），請改選輸出 .glb 的 3D 模型。"
        )
    return glb_candidates[-1]


def build_t2i_task_settings(
    model_type: str,
    concept_prompt: str,
    seed: int = -1,
) -> dict[str, Any]:
    """Build Wan2GP 8-step white-background 1024x1024 T2I settings (verified against defaults/z_image.json)."""
    resolved_model = (model_type or DEFAULT_CONCEPT_T2I_MODEL).strip()
    return {
        "model_type": resolved_model,
        "prompt": concept_prompt.strip(),
        "resolution": "1024x1024",
        "batch_size": 1,
        "num_inference_steps": 8,
        "guidance_scale": 0,
        "seed": seed,
    }


def build_3d_task_settings(
    config: Stage1Config,
    resolved_ref_image: Optional[Path] = None,
) -> dict[str, Any]:
    """Build validated Wan2GP 3D submit_task settings dict from Stage1Config."""
    ref_path = resolved_ref_image or config.reference_image_path
    if not (config.prompt and config.prompt.strip()) and ref_path is None:
        raise RuntimeError(
            "wangp_generate 模式必須填寫 Prompt 或提供參考圖（或切換為 external_import 匯入既有 .glb）"
        )

    model_type = resolve_generator_model(config.generator_model)
    if model_type in _IMAGE_REF_REQUIRED_MODELS and ref_path is None:
        raise RuntimeError(
            f"模型 {model_type} 為圖生 3D（Image-to-3D），必須提供參考圖或啟用自動白底概念圖（auto_concept_t2i）；"
            "若要純文字直接生成 3D，請改選 qwen35_glb_coder。"
        )

    task_settings: dict[str, Any] = {
        "model_type": model_type,
        "prompt": (config.prompt or "").strip(),
        "seed": config.seed,
    }
    if ref_path is not None:
        task_settings["image_refs"] = [str(ref_path)]
        if model_type == "qwen35_glb_coder":
            task_settings["config"] = "input=vision"

    if config.enable_pbr_paint and model_type in _PBR_PAINT_UPSAMPLERS:
        task_settings["temporal_upsampling"] = _PBR_PAINT_UPSAMPLERS[model_type]

    return task_settings


def _await_wan2gp_job(
    job: Any,
    cancel_event: threading.Event,
    stage_label: str,
) -> list[str]:
    while not getattr(job, "done", True):
        if cancel_event.is_set() and hasattr(job, "cancel"):
            job.cancel()
            raise RuntimeError(f"使用者已取消 {stage_label} 任務")
        cancel_event.wait(timeout=0.25)

    if cancel_event.is_set():
        raise RuntimeError(f"使用者已取消 {stage_label} 任務")

    result = job.result()
    if getattr(result, "cancelled", False):
        raise RuntimeError(f"Wan2GP {stage_label} 任務已取消")
    if not getattr(result, "success", False) or not getattr(result, "generated_files", None):
        errors = getattr(result, "errors", None) or [f"Wan2GP {stage_label} 未回傳有效輸出檔案"]
        raise RuntimeError(str(errors[0]))
    return list(result.generated_files)


def run_wan2gp_stage1_pipeline(
    config: Stage1Config,
    dest_glb: Path,
    cancel_event: threading.Event,
    on_log: Optional[LogCallback],
    *,
    submit_task_fn: SubmitTaskFn,
    planner: Optional[DeepyPromptPlanner] = None,
    default_t2i_model: str = DEFAULT_CONCEPT_T2I_MODEL,
) -> Path:
    """Execute Step 1A (Deepy plan) -> Step 1B (8-step T2I concept) -> Step 1C (I23D+Paint / T23D)."""
    output_dir = dest_glb.parent
    output_dir.mkdir(parents=True, exist_ok=True)
    slug = dest_glb.stem.removesuffix("_raw")
    model_type = resolve_generator_model(config.generator_model)

    # Step 1A: Optional stateless Deepy planning
    if config.use_deepy_planner and not (config.concept_prompt and config.concept_prompt.strip()):
        if planner is not None and (config.prompt and config.prompt.strip()):
            if on_log is not None:
                on_log("[Stage1A] Calling Deepy stateless planner...")
            plan = planner.plan(config.prompt, seed=config.seed if config.seed >= 0 else 42)
            config.concept_prompt = plan.concept_image_prompt
            if on_log is not None:
                on_log(
                    f"[Stage1A] Deepy plan ready: category={plan.category.value}, "
                    f"rig={plan.rig_enabled}, rec_model={plan.recommended_generator_model} | {plan.rationale}"
                )
    if cancel_event.is_set():
        raise RuntimeError("使用者已取消 Stage 1 生成任務")

    # Step 1B: Auto 8-step T2I white-background concept image when I23D lacks manual reference image
    resolved_ref = config.reference_image_path
    if model_type in _IMAGE_REF_REQUIRED_MODELS and resolved_ref is None and config.auto_concept_t2i:
        t2i_model = (config.concept_t2i_model or default_t2i_model).strip()
        concept_text = (config.concept_prompt or "").strip() or (
            f"{(config.prompt or '').strip()}, isolated single subject, pure white studio background, "
            "full object visible without cropping, front three-quarter view, even diffuse studio lighting, no text"
        )
        if not (config.concept_prompt and config.concept_prompt.strip()):
            config.concept_prompt = concept_text

        t2i_settings = build_t2i_task_settings(t2i_model, concept_text, seed=config.seed)
        if on_log is not None:
            on_log(f"[Stage1B] Submitting 8-step T2I concept image task: model_type={t2i_model} (1024x1024)")
        t2i_job = submit_task_fn(t2i_settings)
        t2i_files = _await_wan2gp_job(t2i_job, cancel_event, "Stage 1B T2I 概念圖")
        img_src = select_generated_image(t2i_files)
        if img_src is None or not img_src.is_file():
            raise RuntimeError(f"Stage 1B T2I 未產出有效概念圖檔（收到: {t2i_files}）")

        concept_dest = output_dir / f"{slug}_concept.png"
        if img_src.resolve() != concept_dest.resolve():
            shutil.copy2(img_src, concept_dest)
        resolved_ref = concept_dest
        if on_log is not None:
            on_log(f"[Stage1B] Concept image saved: {concept_dest.name}")

    if cancel_event.is_set():
        raise RuntimeError("使用者已取消 Stage 1 生成任務")

    # Step 1C: 3D Generation (I23D + PBR Paint or Text-to-3D)
    task_settings = build_3d_task_settings(config, resolved_ref_image=resolved_ref)
    if on_log is not None:
        on_log(
            f"[Stage1C] Submitting 3D task to Wan2GP: model_type={task_settings['model_type']}, "
            f"pbr_paint={task_settings.get('temporal_upsampling', 'none')}, "
            f"has_ref={bool(task_settings.get('image_refs'))}"
        )
    job_3d = submit_task_fn(task_settings)
    files_3d = _await_wan2gp_job(job_3d, cancel_event, "Stage 1C 3D 生成")
    return select_generated_glb(files_3d)
