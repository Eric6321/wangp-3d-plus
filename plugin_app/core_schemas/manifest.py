"""Asset manifest, artifact paths, summary, error record, and adapter result schemas."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Generic, Literal, Optional, TypeVar

from pydantic import BaseModel, Field

from .configs import Stage1Config, Stage2Config, Stage3Config, Stage4BConfig
from .enums import AssetCategory, JobStatus, PipelineStage
from .reports import GodotLodReport, RawMeshMetrics, RigReport, Stage2MetricsReport


class ArtifactPaths(BaseModel):
    """所有路徑皆儲存相對於 workspaces/{asset_id}/ 的 POSIX 相對路徑。"""

    concept_image_png: Optional[str] = None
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
    """單一資產任務的唯一真相來源，持久化為 asset_manifest.json。"""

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
        """依據是否啟用骨架，自動決定送入 Stage 4B 與發佈的最終模型。"""
        if self.stage3_config.enabled and self.artifacts.rigged_final_glb:
            return self.artifacts.rigged_final_glb
        return self.artifacts.lowpoly_baked_glb


class AssetSummary(BaseModel):
    """歷史資產清單用輕量摘要模型。"""

    asset_id: str
    asset_name: str
    category: AssetCategory
    status: JobStatus
    rig_enabled: bool
    updated_at: datetime
    active_glb_rel: Optional[str] = None

    @classmethod
    def from_manifest(cls, manifest: AssetManifest) -> AssetSummary:
        return cls(
            asset_id=manifest.asset_id,
            asset_name=manifest.asset_name,
            category=manifest.category,
            status=manifest.status,
            rig_enabled=manifest.stage3_config.enabled,
            updated_at=manifest.updated_at,
            active_glb_rel=manifest.active_delivery_glb(),
        )


T = TypeVar("T")


class AdapterResult(BaseModel, Generic[T]):
    """所有引擎 Adapter 統一的執行回傳封裝。"""

    success: bool
    exit_code: int = 0
    duration_sec: float = 0.0
    data: Optional[T] = None
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    log_path: Optional[Path] = None
