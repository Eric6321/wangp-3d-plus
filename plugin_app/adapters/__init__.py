"""Modules 3-6: External engine adapters (WanGP, Blender, UniRig, Godot)."""
from __future__ import annotations

from .adapter_blender import BlenderAdapter
from .adapter_godot import GodotAdapter
from .adapter_unirig import UniRigAdapter
from .adapter_wangp import WanGPAdapter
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
    "BlenderAdapter",
    "UniRigAdapter",
    "GodotAdapter",
]
