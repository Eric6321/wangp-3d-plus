"""Manifest <-> Gradio form synchronization and input validation for 3D Asset Studio."""
from __future__ import annotations

from pathlib import Path
import re
from typing import Any, Callable, Optional

from PIL import Image

from plugin_app.core_schemas import (
    AssetCategory,
    AssetManifest,
    CategoryPresetConfig,
    RemeshEngine,
    Stage1Config,
    Stage2Config,
    Stage3Config,
    Stage4BConfig,
)

IMAGE_REF_MODELS = frozenset({"hunyuan3d_21_shape", "pixal3d", "trellis2_shape"})
_ANSI_ESCAPE_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")


def strip_ansi_codes(text: str) -> str:
    """Strip ANSI terminal escape sequences (e.g. Godot console colors) from log text."""
    if not text:
        return ""
    return _ANSI_ESCAPE_RE.sub("", text)


def load_preview_image(path: Path) -> Optional[Image.Image]:
    """Load an image file into an in-memory PIL.Image copy so file handles close immediately."""
    try:
        if not path.is_file():
            return None
        with Image.open(path) as img:
            return img.copy()
    except Exception:
        return None


def compute_asset_visual_signature(manifest: AssetManifest) -> str:
    """Compute a deterministic signature of all visual artifacts for flicker-free UI change detection."""
    art = manifest.artifacts
    g3 = manifest.reports.gate3_godot_lod
    g3_snaps = len(g3.snapshots) if g3 is not None else 0
    g3_passed = g3.gate_passed if g3 is not None else None
    updated_iso = manifest.updated_at.isoformat() if manifest.updated_at else ""
    parts = (
        manifest.asset_id,
        manifest.status.value,
        updated_iso,
        manifest.stage1_config.concept_prompt or "",
        art.concept_image_png or "",
        art.raw_highpoly_glb or "",
        art.lowpoly_baked_glb or "",
        art.rigged_final_glb or "",
        str(g3_snaps),
        str(g3_passed),
    )
    return "|".join(parts)


def resolve_viewer_version(manifest: AssetManifest) -> str:
    """Select the highest available 3D viewer version for the asset."""
    if manifest.artifacts.rigged_final_glb:
        return "rigged"
    if manifest.artifacts.lowpoly_baked_glb:
        return "baked"
    return "raw"


def build_lod_views(
    resolve_file_fn: Callable[[str, str], Path],
    manifest: AssetManifest,
) -> tuple[list[tuple[Image.Image, str]], list[list[str]]]:
    """Build PIL-backed 6-image Godot LOD gallery and stringified 2D table rows."""
    report = manifest.reports.gate3_godot_lod
    if report is None:
        return [], []
    gallery_items: list[tuple[Image.Image, str]] = []
    table_rows: list[list[str]] = []
    gate_label = "PASS" if report.gate_passed else "FAIL"
    for snap in report.snapshots:
        dist_label = f"{snap.distance_m:g}m"
        for rel, kind in (
            (snap.shaded_png_rel, "Shaded"),
            (snap.wireframe_png_rel, "Wire"),
        ):
            try:
                abs_path = resolve_file_fn(manifest.asset_id, rel)
                pil_img = load_preview_image(abs_path)
                if pil_img is not None:
                    gallery_items.append((pil_img, f"{dist_label} {kind} ({snap.rendered_triangles} tris)"))
            except (PermissionError, FileNotFoundError):
                pass
        table_rows.append(
            [
                dist_label,
                str(snap.rendered_triangles),
                f"{snap.reduction_ratio * 100:.1f}%",
                gate_label,
            ]
        )
    return gallery_items, table_rows


def load_concept_preview_image(
    resolve_file_fn: Callable[[str, str], Path],
    manifest: AssetManifest,
) -> Optional[Image.Image]:
    """Load the auto-generated Stage 1B white-background concept image as PIL.Image."""
    if not manifest.artifacts.concept_image_png:
        return None
    try:
        abs_path = resolve_file_fn(manifest.asset_id, manifest.artifacts.concept_image_png)
        return load_preview_image(abs_path)
    except (PermissionError, FileNotFoundError):
        return None


def parse_distances(raw: str) -> list[float]:
    """Parse comma-separated meter distances with clear Traditional Chinese error messages."""
    parts = [part.strip() for part in (raw or "").split(",") if part.strip()]
    if len(parts) < 2:
        raise ValueError("測試距離至少需輸入 2 個正數（以逗號分隔，例如：2.0,12.0,35.0）")
    try:
        vals = [float(p) for p in parts]
    except ValueError as exc:
        raise ValueError(f"測試距離格式錯誤（僅允許數字與逗號）: {raw!r}") from exc
    return vals


def validate_stage1_form(
    *,
    s1_mode: str,
    s1_ext: str,
    s1_model: str,
    s1_prompt: str,
    s1_ref_image: Optional[str],
    s1_auto_concept_t2i: bool = True,
    s1_concept_prompt: str = "",
) -> Optional[str]:
    """Return a user-friendly Chinese validation message if Stage 1 inputs are incomplete."""
    if s1_mode == "external_import" and not (s1_ext and s1_ext.strip()):
        return "參數不足：external_import 模式請先填入有效的本機 .glb 路徑"
    if s1_mode == "wangp_generate":
        has_text = bool((s1_prompt and s1_prompt.strip()) or (s1_concept_prompt and s1_concept_prompt.strip()))
        if s1_model in IMAGE_REF_MODELS and not s1_ref_image and not s1_auto_concept_t2i:
            return (
                f"參數不足：{s1_model} 為圖生 3D，請上傳參考圖，或勾選「缺圖自動生白底概念圖」"
                "（或改選 qwen35_glb_coder 純文字生成 3D）"
            )
        if not has_text and not s1_ref_image:
            return "參數不足：wangp_generate 模式請先填寫自然語言描述 / Prompt 或上傳參考圖（或改選 external_import）"
    return None


def build_stage_configs_from_form(
    *,
    preset: CategoryPresetConfig,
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
    existing: Optional[AssetManifest] = None,
) -> tuple[Stage1Config, Stage2Config, Stage3Config, Stage4BConfig]:
    """Construct validated Stage 1~4B Pydantic configs from Gradio form inputs."""
    base_s2 = existing.stage2_config if existing is not None else preset.stage2
    base_s3 = existing.stage3_config if existing is not None else preset.stage3
    base_s4b = existing.stage4b_config if existing is not None else preset.stage4b

    s1 = Stage1Config(
        mode=s1_mode,  # type: ignore[arg-type]
        prompt=(s1_prompt.strip() if s1_prompt and s1_prompt.strip() else None),
        reference_image_path=Path(s1_ref_image) if s1_ref_image else None,
        generator_model=(s1_model or "hunyuan3d_21_shape").strip(),
        enable_pbr_paint=bool(s1_pbr_paint),
        use_deepy_planner=bool(s1_use_deepy),
        auto_concept_t2i=bool(s1_auto_t2i),
        concept_prompt=(s1_concept_prompt or "").strip(),
        seed=int(s1_seed),
        external_source_path=Path(s1_ext.strip()) if (s1_ext and s1_ext.strip()) else None,
    )
    s2 = base_s2.model_copy(
        update={
            "target_faces": int(s2_faces),
            "budget_max_triangles": int(s2_budget),
            "remesh_engine": RemeshEngine(s2_engine),
            "texture_size": int(s2_tex),
            "use_optix": bool(s2_optix),
        }
    )
    s3 = base_s3.model_copy(
        update={
            "enabled": bool(s3_en),
            "seed": int(s3_seed),
        }
    )
    s4b = base_s4b.model_copy(
        update={
            "distances_m": parse_distances(s4b_dist),
            "mesh_lod_threshold": float(s4b_thresh),
            "disable_lod_for_export": bool(s4b_no_lod),
        }
    )
    return s1, s2, s3, s4b


def extract_form_values_from_manifest(manifest: AssetManifest) -> tuple[Any, ...]:
    """Extract left-panel Gradio widget values from a loaded AssetManifest (P2-1)."""
    s1 = manifest.stage1_config
    s2 = manifest.stage2_config
    s3 = manifest.stage3_config
    s4b = manifest.stage4b_config

    ref_img: Optional[str] = None
    if s1.reference_image_path is not None and Path(s1.reference_image_path).is_file():
        ref_img = str(s1.reference_image_path)

    model_val = s1.generator_model
    if model_val in {"hunyuan3d_v2", "hunyuan3d_21"}:
        model_val = "hunyuan3d_21_shape"

    return (
        manifest.asset_name,
        manifest.category.value,
        s1.mode,
        str(s1.external_source_path) if s1.external_source_path else "",
        model_val,
        s1.prompt or "",
        ref_img,
        bool(s1.enable_pbr_paint),
        bool(s1.use_deepy_planner),
        bool(s1.auto_concept_t2i),
        s1.concept_prompt or "",
        int(s1.seed),
        int(s2.target_faces),
        int(s2.budget_max_triangles),
        s2.remesh_engine.value,
        int(s2.texture_size),
        bool(s2.use_optix),
        bool(s3.enabled),
        int(s3.seed),
        ",".join(str(d) for d in s4b.distances_m),
        float(s4b.mesh_lod_threshold),
        bool(s4b.disable_lod_for_export),
    )


def format_manual_edit_guidance(info: dict[str, object]) -> str:
    """Format actionable export target and Gate 2 checklist after launching Blender GUI (P2-3)."""
    export_target = info.get("export_target", "03_rigged/<slug>_rigged.glb")
    return (
        f"已啟動 Blender GUI (PID={info.get('pid')}, status={info.get('status')})\n"
        f"請於精修／綁定完成後將 .glb 匯出至：{export_target}\n"
        "Gate 2 驗收條件：1) 變形骨骼 >= 1 且有根骨骼  2) 無循環骨骼  "
        "3) 無負縮放  4) 無權重頂點 <= 5%  5) 保留 Base Color PBR 貼圖。"
    )
