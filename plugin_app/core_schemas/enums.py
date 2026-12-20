"""Core enumerations for WanGP 3D Asset Studio."""
from __future__ import annotations

from enum import Enum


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
    MANUAL_BLENDER = "manual_blender"
    AUTO_RIG_PRO = "auto_rig_pro"
