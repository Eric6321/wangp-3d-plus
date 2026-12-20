"""Module 1: Core Pydantic v2 schemas, repository, and preset loader."""
from __future__ import annotations

from .configs import (
    BlenderRuntimeConfig,
    CategoryPresetConfig,
    DeepyAssetPlan,
    ExecutionConfig,
    GodotRuntimeConfig,
    PathsConfig,
    PresetsFileConfig,
    RuntimeEnvConfig,
    Stage1Config,
    Stage2Config,
    Stage3Config,
    Stage4BConfig,
)
from .enums import (
    AssetCategory,
    JobStatus,
    PipelineStage,
    RemeshEngine,
    RiggerEngine,
)
from .manifest import (
    AdapterResult,
    ArtifactPaths,
    AssetManifest,
    AssetSummary,
    ErrorRecord,
    StageReports,
)
from .preset_loader import PresetLoader
from .reports import (
    GodotLodReport,
    LodSnapshotMetric,
    RawMeshMetrics,
    RigReport,
    Stage2MetricsReport,
)
from .repository import ManifestRepository

__all__ = [
    # Enums
    "AssetCategory",
    "JobStatus",
    "PipelineStage",
    "RemeshEngine",
    "RiggerEngine",
    # Configs
    "PathsConfig",
    "ExecutionConfig",
    "BlenderRuntimeConfig",
    "GodotRuntimeConfig",
    "RuntimeEnvConfig",
    "DeepyAssetPlan",
    "Stage1Config",
    "Stage2Config",
    "Stage3Config",
    "Stage4BConfig",
    "CategoryPresetConfig",
    "PresetsFileConfig",
    # Reports
    "RawMeshMetrics",
    "Stage2MetricsReport",
    "RigReport",
    "LodSnapshotMetric",
    "GodotLodReport",
    # Manifest & Results
    "ArtifactPaths",
    "StageReports",
    "ErrorRecord",
    "AssetManifest",
    "AssetSummary",
    "AdapterResult",
    # Services
    "ManifestRepository",
    "PresetLoader",
]
