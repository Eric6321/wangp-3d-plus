"""Gate verification report schemas for Stages 1 through 4B."""
from __future__ import annotations

from pydantic import BaseModel, Field


class RawMeshMetrics(BaseModel):
    """Gate 0：原始高模體檢報告。"""

    file_size_bytes: int = Field(ge=0)
    mesh_count: int = Field(ge=0)
    vertex_count: int = Field(ge=0)
    triangle_count: int = Field(ge=0)
    material_count: int = Field(ge=0)
    bbox_meters: tuple[float, float, float]
    gate_passed: bool


class Stage2MetricsReport(BaseModel):
    """Gate 1：對應 verify_glb_metrics.py 輸出的重拓撲與烘焙驗收報告。"""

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
    """Gate 2：UniRig 綁定與 Blender 標準化後的骨架驗收報告。"""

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
    """Gate 3：Godot 4 兩段式實機 LOD 驗收報告。"""

    godot_version: str
    import_errors_count: int = Field(ge=0)
    memory_leaks_count: int = Field(ge=0)
    lod_threshold: float
    base_triangles: int = Field(ge=0)
    bound_materials: list[str] = Field(default_factory=list)
    snapshots: list[LodSnapshotMetric] = Field(default_factory=list)
    lod_monotonic_decreasing: bool
    gate_passed: bool
