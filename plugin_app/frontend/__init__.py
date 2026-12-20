"""WanGP plugin UI tab and Three.js interactive asset viewer."""
from __future__ import annotations

from .wangp_tab import (
    STATIC_DIR,
    build_studio_tab,
    create_standalone_app,
    launch_standalone,
)

__all__ = [
    "STATIC_DIR",
    "build_studio_tab",
    "create_standalone_app",
    "launch_standalone",
]
