"""
WanGP 3D Asset Studio — core_schemas Pydantic v2 資料契約參考實作

模組遷移定位：
此檔為規格基準，Phase 1 拆分落地至 `plugin_app/core_schemas/` 後，
所有正式程式碼僅能從 `plugin_app.core_schemas` 匯入，禁止雙份維護。
"""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Generic, Literal, Optional, TypeVar
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class AssetCategory(str, Enum):
    PROP = "prop"
    BUILDING = "building"
    UNIT = "unit"
    HERO = "hero"
    CREATURE = "creature"


class PipelineStage(str, Enum):
    STAGE1_GENERATE = "stage1_generate"
    STAGE2_OPTIMIZE = "stage2_optimize"
    STAGE3_RIG = "stage3_rig"
    STAGE4B_GODOT_LOD = "stage4b_godot_lod"


class JobStatus(str, Enum):
    CREATED = "CREATED"
    GENERATING = "GENERATING"
    GENERATED = "GENERATED"
    OPTIMIZING = "OPTIMIZING"
    OPTIMIZED = "OPTIMIZED"
    RIGGING = "RIGGING"
    RIGGED = "RIGGED"
    MANUAL_EDITING = "MANUAL_EDITING"
    VERIFYING_LOD = "VERIFYING_LOD"
    VERIFIED = "VERIFIED"
    PUBLISHED = "PUBLISHED"
    FAILED = "FAILED"


class RemeshEngine(str, Enum):
    REQUAD = "requad"
    AUTOREMESHER = "autoremesher"
    QUADRIFLOW = "quadriflow"


class RiggerEngine(str, Enum):
    UNIRIG = "unirig"
    SKINTOKENS = "skintokens"  # 預留未來擴充


class PathsConfig(BaseModel):
    """對應 configs/runtime_env.yaml 的 paths 區段"""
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
    """對應 configs/runtime_env.yaml 的 execution 區段"""
    model_config = ConfigDict(frozen=True, extra="forbid")

    stage2_timeout_sec: int = Field(default=300, ge=30, le=1800)
    stage3_timeout_sec: int = Field(default=240, ge=30, le=1200)
    stage4b_timeout_sec: int = Field(default=120, ge=20, le=600)
    gpu_cooldown_sec: float = Field(default=1.5, ge=0.0, le=10.0)


class BlenderRuntimeConfig(BaseModel):
    """對應 configs/runtime_env.yaml 的 blender_runtime 區段"""
    model_config = ConfigDict(frozen=True, extra="forbid")

    use_factory_startup: bool = False
    compute_device: str = "OPTIX"
    expected_addons: list[str] = Field(default_factory=list)


class GodotRuntimeConfig(BaseModel):
    """對應 configs/runtime_env.yaml 的 godot_runtime 區段"""
    model_config = ConfigDict(frozen=True, extra="forbid")

    offscreen_position: tuple[int, int] = (-32000, -32000)
    default_resolution: tuple[int, int] = (1024, 1024)


class RuntimeEnvConfig(BaseModel):
    """從 configs/runtime_env.yaml 載入的本機執行環境路徑與逾時設定"""
    model_config = ConfigDict(frozen=True, extra="forbid")

    paths: PathsConfig
    execution: ExecutionConfig = Field(default_factory=ExecutionConfig)
    blender_runtime: BlenderRuntimeConfig = Field(default_factory=BlenderRuntimeConfig)
    godot_runtime: GodotRuntimeConfig = Field(default_factory=GodotRuntimeConfig)


class Stage1Config(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["wangp_generate", "external_import"] = "wangp_generate"
    prompt: Optional[str] = None
    reference_image_path: Optional[Path] = None
    generator_model: str = "hunyuan3d_v2"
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
    """單一資產分類預設組態"""
    model_config = ConfigDict(extra="forbid")

    display_name: str
    stage2: Stage2Config
    stage3: Stage3Config
    stage4b: Stage4BConfig


class PresetsFileConfig(BaseModel):
    """對應 configs/presets.yaml 的整檔驗證模型"""
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.0"] = "1.0"
    remesh_fallback_order: list[RemeshEngine]
    presets: dict[AssetCategory, CategoryPresetConfig]


class RawMeshMetrics(BaseModel):
    """Gate 0：原始高模體檢報告"""
    file_size_bytes: int = Field(ge=0)
    mesh_count: int = Field(ge=0)
    vertex_count: int = Field(ge=0)
    triangle_count: int = Field(ge=0)
    material_count: int = Field(ge=0)
    bbox_meters: tuple[float, float, float]
    gate_passed: bool


class Stage2MetricsReport(BaseModel):
    """Gate 1：對應 verify_glb_metrics.py 輸出的重拓撲與烘焙驗收報告"""
    triangle_count: int = Field(ge=0)
    vertex_count: int = Field(ge=0)
    budget_limit: int = Field(ge=1)
    uv_channels: int = Field(ge=0)
    origin_bottom_offset_m: float
    albedo_non_black: bool
    normal_non_black: bool
    roughness_non_black: bool
    texture_resolution: tuple[int, int]
    gate_passed: bool
    warnings: list[str] = Field(default_factory=list)


class RigReport(BaseModel):
    """Gate 2：UniRig 綁定與 Blender 標準化後的骨架驗收報告"""
    engine_used: str
    seed_used: int
    bone_count: int = Field(ge=0)
    root_bone_names: list[str]
    has_cyclic_hierarchy: bool = False
    has_negative_scale: bool = False
    unskinned_vertex_ratio: float = Field(ge=0.0, le=1.0)
    textures_preserved: bool
    is_manual_edited: bool = False
    gate_passed: bool
    warnings: list[str] = Field(default_factory=list)


class LodSnapshotMetric(BaseModel):
    distance_m: float
    shaded_png_rel: str
    wireframe_png_rel: str
    rendered_triangles: int = Field(ge=0)
    reduction_ratio: float = Field(ge=0.0, le=1.0)


class GodotLodReport(BaseModel):
    """Gate 3：Godot 4 兩段式實機 LOD 驗收報告"""
    godot_version: str
    import_errors_count: int = Field(ge=0)
    memory_leaks_count: int = Field(ge=0)
    lod_threshold: float
    base_triangles: int = Field(ge=0)
    bound_materials: list[str] = Field(default_factory=list)
    snapshots: list[LodSnapshotMetric] = Field(default_factory=list)
    lod_monotonic_decreasing: bool
    gate_passed: bool


class ArtifactPaths(BaseModel):
    """所有路徑皆儲存相對於 workspaces/{asset_id}/ 的 POSIX 相對路徑"""
    raw_highpoly_glb: Optional[str] = None
    lowpoly_baked_glb: Optional[str] = None
    work_blend: Optional[str] = None
    rigged_raw_fbx: Optional[str] = None
    rigged_final_glb: Optional[str] = None
    published_target_path: Optional[str] = None


class StageReports(BaseModel):
    gate0_raw: Optional[RawMeshMetrics] = None
    gate1_optimize: Optional[Stage2MetricsReport] = None
    gate2_rig: Optional[RigReport] = None
    gate3_godot_lod: Optional[GodotLodReport] = None


class ErrorRecord(BaseModel):
    stage: PipelineStage
    error_code: str
    message: str
    log_rel_path: Optional[str] = None
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class AssetManifest(BaseModel):
    """單一資產任務的唯一真相來源，持久化為 asset_manifest.json"""
    schema_version: Literal["1.0"] = "1.0"
    asset_id: str
    asset_name: str
    slug: str
    category: AssetCategory
    status: JobStatus = JobStatus.CREATED
    last_valid_status: JobStatus = JobStatus.CREATED

    stage1_config: Stage1Config = Field(default_factory=Stage1Config)
    stage2_config: Stage2Config = Field(default_factory=Stage2Config)
    stage3_config: Stage3Config = Field(default_factory=Stage3Config)
    stage4b_config: Stage4BConfig = Field(default_factory=Stage4BConfig)

    artifacts: ArtifactPaths = Field(default_factory=ArtifactPaths)
    reports: StageReports = Field(default_factory=StageReports)
    last_error: Optional[ErrorRecord] = None

    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    def active_delivery_glb(self) -> Optional[str]:
        """依據是否啟用骨架，自動決定送入 Stage 4B 與發佈的最終模型"""
        if self.stage3_config.enabled and self.artifacts.rigged_final_glb:
            return self.artifacts.rigged_final_glb
        return self.artifacts.lowpoly_baked_glb


T = TypeVar("T")


class AdapterResult(BaseModel, Generic[T]):
    """所有引擎 Adapter 統一的執行回傳封裝"""
    success: bool
    exit_code: int = 0
    duration_sec: float = 0.0
    data: Optional[T] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    log_path: Optional[Path] = None
