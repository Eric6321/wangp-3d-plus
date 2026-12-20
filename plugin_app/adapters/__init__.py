"""Modules 3-6: External engine adapters (WanGP, Blender, UniRig, Godot)."""
from __future__ import annotations

from .adapter_blender import BlenderAdapter
from .adapter_godot import GodotAdapter
from .adapter_unirig import UniRigAdapter
from .adapter_wangp import WanGPAdapter
from .deepy_planner import DeepyPromptPlanner
from .wan2gp_stage1 import (
    DEFAULT_CONCEPT_T2I_MODEL,
    build_3d_task_settings,
    build_t2i_task_settings,
    run_wan2gp_stage1_pipeline,
    select_generated_glb,
    select_generated_image,
)
from .base import (
    IBlenderAdapter,
    IGodotAdapter,
    IModelSourceAdapter,
    IRiggerAdapter,
    ISubprocessResult,
    ISubprocessRunner,
    LogCallback,
)

__all__ = [
    "LogCallback",
    "ISubprocessResult",
    "ISubprocessRunner",
    "IModelSourceAdapter",
    "IBlenderAdapter",
    "IRiggerAdapter",
    "IGodotAdapter",
    "WanGPAdapter",
    "DeepyPromptPlanner",
    "DEFAULT_CONCEPT_T2I_MODEL",
    "build_3d_task_settings",
    "build_t2i_task_settings",
    "run_wan2gp_stage1_pipeline",
    "select_generated_glb",
    "select_generated_image",
    "BlenderAdapter",
    "UniRigAdapter",
    "GodotAdapter",
]
