"""Configuration contracts for runtime environment, pipeline stages, and presets."""
from __future__ import annotations

from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .enums import AssetCategory, RemeshEngine, RiggerEngine


class PathsConfig(BaseModel):
    """對應 configs/runtime_env.yaml 的 paths 區段。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    workspaces_root: Path
    engine_scripts_root: Path
    lowpoly_remesher_root: Path
    blender_exe: Path
    unirig_python_exe: Path
    unirig_repo_root: Path
    godot_exe: Path
    godot_sandbox_project: Path
    default_publish_target: Optional[Path] = None


class ExecutionConfig(BaseModel):
    """對應 configs/runtime_env.yaml 的 execution 區段。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    stage2_timeout_sec: int = Field(default=300, ge=30, le=1800)
    stage3_timeout_sec: int = Field(default=240, ge=30, le=1200)
    stage4b_timeout_sec: int = Field(default=120, ge=20, le=600)
    gpu_cooldown_sec: float = Field(default=1.5, ge=0.0, le=10.0)


class BlenderRuntimeConfig(BaseModel):
    """對應 configs/runtime_env.yaml 的 blender_runtime 區段。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    use_factory_startup: bool = False
    compute_device: str = "OPTIX"
    expected_addons: list[str] = Field(default_factory=list)


class GodotRuntimeConfig(BaseModel):
    """對應 configs/runtime_env.yaml 的 godot_runtime 區段。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    offscreen_position: tuple[int, int] = (-32000, -32000)
    default_resolution: tuple[int, int] = (1024, 1024)


class RuntimeEnvConfig(BaseModel):
    """從 configs/runtime_env.yaml 載入的本機執行環境路徑與逾時設定。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    paths: PathsConfig
    execution: ExecutionConfig = Field(default_factory=ExecutionConfig)
    blender_runtime: BlenderRuntimeConfig = Field(default_factory=BlenderRuntimeConfig)
    godot_runtime: GodotRuntimeConfig = Field(default_factory=GodotRuntimeConfig)


class DeepyAssetPlan(BaseModel):
    """Deepy 無狀態智慧規劃產出的結構化 3D 資產生成計畫。"""

    model_config = ConfigDict(extra="ignore")

    asset_name: str = Field(min_length=1)
    category: AssetCategory = AssetCategory.PROP
    rig_enabled: bool = False
    optimized_3d_prompt: str = Field(min_length=1)
    concept_image_prompt: str = Field(min_length=1)
    recommended_generator_model: str = "hunyuan3d_21_shape"
    rationale: str = ""


class Stage1Config(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["wangp_generate", "external_import"] = "wangp_generate"
    prompt: Optional[str] = None
    reference_image_path: Optional[Path] = None
    generator_model: str = "hunyuan3d_21_shape"
    enable_pbr_paint: bool = True
    use_deepy_planner: bool = True
    auto_concept_t2i: bool = True
    concept_t2i_model: str = ""
    concept_prompt: str = ""
    seed: int = Field(default=-1, ge=-1)
    external_source_path: Optional[Path] = None

    @model_validator(mode="after")
    def validate_external_source(self) -> Stage1Config:
        if self.mode == "external_import" and self.external_source_path is None:
            raise ValueError("external_import 模式必須指定 external_source_path")
        return self


class Stage2Config(BaseModel):
    model_config = ConfigDict(extra="forbid")

    preset: Literal["prop", "unit", "hero"] = "prop"
    target_faces: int = Field(default=5000, ge=500, le=80000)
    budget_max_triangles: int = Field(default=11000, ge=500, le=200000)
    remesh_engine: RemeshEngine = RemeshEngine.REQUAD
    texture_size: Literal[1024, 2048, 4096] = 2048
    use_optix: bool = True
    auto_extrusion: bool = True
    ground_to_origin: bool = True
    face_negative_y: bool = True


class Stage3Config(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    engine: RiggerEngine = RiggerEngine.UNIRIG
    seed: int = Field(default=42, ge=0)
    preserve_textures: bool = True
    auto_normalize_blender: bool = True
    export_format: Literal["glb"] = "glb"


class Stage4BConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    distances_m: list[float] = Field(default_factory=lambda: [2.0, 15.0, 40.0])
    mesh_lod_threshold: float = Field(default=1.0, ge=0.0, le=4.0)
    resolution: tuple[int, int] = (1024, 1024)
    disable_lod_for_export: bool = False
    clean_import_cache: bool = True
    import_template: str = "static_prop.import.tmpl"

    @field_validator("distances_m")
    @classmethod
    def validate_distances(cls, v: list[float]) -> list[float]:
        if len(v) < 2 or any(d <= 0 for d in v):
            raise ValueError("至少需要 2 個大於 0 公尺的測試距離")
        if len(set(v)) != len(v):
            raise ValueError("測試距離不可重複")
        return sorted(v)


class CategoryPresetConfig(BaseModel):
    """單一資產分類預設組態。"""

    model_config = ConfigDict(extra="forbid")

    display_name: str
    stage2: Stage2Config
    stage3: Stage3Config
    stage4b: Stage4BConfig


class PresetsFileConfig(BaseModel):
    """對應 configs/presets.yaml 的整檔驗證模型。"""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = "1.0"
    remesh_fallback_order: list[RemeshEngine]
    presets: dict[AssetCategory, CategoryPresetConfig]
