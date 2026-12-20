"""Module 3: WanGP model source adapter (Stage 1 generation / external import + Gate 0)."""
from __future__ import annotations

from pathlib import Path
import shutil
import threading
import time
from typing import Callable, Optional

from pygltflib import GLTF2

from plugin_app.core_schemas import AdapterResult, RawMeshMetrics, Stage1Config

from .base import IModelSourceAdapter, LogCallback

GenerateHook = Callable[
    [Stage1Config, Path, threading.Event, Optional[LogCallback]],
    Path,
]

# glTF 2.0 primitive rendering modes
_MODE_TRIANGLES = 4
_MODE_TRIANGLE_STRIP = 5
_MODE_TRIANGLE_FAN = 6


class WanGPAdapter(IModelSourceAdapter):
    """Stage 1 轉接器：支援外部 .glb 匯入與可注入的 WanGP 原生生成掛鉤，並執行 Gate 0 體檢。"""

    def __init__(self, generate_fn: Optional[GenerateHook] = None) -> None:
        self._generate_fn = generate_fn

    def acquire_raw_model(
        self,
        workspace_dir: Path,
        slug: str,
        config: Stage1Config,
        cancel_event: threading.Event,
        on_log: Optional[LogCallback] = None,
    ) -> AdapterResult[tuple[Path, RawMeshMetrics]]:
        t0 = time.monotonic()
        ws = Path(workspace_dir)
        dest_glb = ws / "01_raw" / f"{slug}_raw.glb"
        dest_glb.parent.mkdir(parents=True, exist_ok=True)

        if cancel_event.is_set():
            return AdapterResult(
                success=False,
                exit_code=-1,
                duration_sec=round(time.monotonic() - t0, 4),
                error_code="E9002_USER_CANCELLED",
                error_message="Stage 1 cancelled before start",
            )

        if config.mode == "external_import":
            src = Path(config.external_source_path) if config.external_source_path else None
            if src is None or not src.is_file():
                failed = self._failed_metrics(0)
                return AdapterResult(
                    success=False,
                    exit_code=1,
                    duration_sec=round(time.monotonic() - t0, 4),
                    data=(dest_glb, failed),
                    error_code="E1002_INVALID_GLB_GATE0",
                    error_message=f"外部來源模型不存在: {src}",
                )
            if src.resolve() != dest_glb.resolve():
                shutil.copy2(src, dest_glb)
            if on_log:
                on_log(f"[Stage1] Imported external GLB: {src} -> {dest_glb}")
        elif config.mode == "wangp_generate":
            if self._generate_fn is None:
                return AdapterResult(
                    success=False,
                    exit_code=1,
                    duration_sec=round(time.monotonic() - t0, 4),
                    error_code="E1001_GENERATION_FAILED",
                    error_message="WanGP 3D generator hook is not wired yet",
                )
            try:
                generated_path = Path(self._generate_fn(config, dest_glb, cancel_event, on_log))
                if generated_path.resolve() != dest_glb.resolve() and generated_path.is_file():
                    shutil.copy2(generated_path, dest_glb)
            except Exception as exc:
                return AdapterResult(
                    success=False,
                    exit_code=1,
                    duration_sec=round(time.monotonic() - t0, 4),
                    error_code="E1001_GENERATION_FAILED",
                    error_message=f"WanGP 生成例外: {exc}",
                )
        else:
            return AdapterResult(
                success=False,
                exit_code=1,
                duration_sec=round(time.monotonic() - t0, 4),
                error_code="E1001_GENERATION_FAILED",
                error_message=f"不支援的 Stage 1 模式: {config.mode}",
            )

        metrics = self._inspect_raw_glb(dest_glb)
        duration = round(time.monotonic() - t0, 4)

        if not metrics.gate_passed:
            return AdapterResult(
                success=False,
                exit_code=2,
                duration_sec=duration,
                data=(dest_glb, metrics),
                error_code="E1002_INVALID_GLB_GATE0",
                error_message=(
                    f"Gate 0 體檢未通過: meshes={metrics.mesh_count}, "
                    f"tris={metrics.triangle_count}, bytes={metrics.file_size_bytes}"
                ),
            )

        if on_log:
            on_log(
                f"[Stage1][Gate0 PASS] meshes={metrics.mesh_count}, "
                f"verts={metrics.vertex_count}, tris={metrics.triangle_count}, "
                f"bbox={metrics.bbox_meters}"
            )
        return AdapterResult(
            success=True,
            exit_code=0,
            duration_sec=duration,
            data=(dest_glb, metrics),
        )

    @classmethod
    def _inspect_raw_glb(cls, glb_path: Path) -> RawMeshMetrics:
        """以 pygltflib 執行純 CPU Gate 0 高模體檢。"""
        if not glb_path.is_file():
            return cls._failed_metrics(0)

        file_size = glb_path.stat().st_size
        if file_size <= 0:
            return cls._failed_metrics(0)

        try:
            gltf = GLTF2().load(str(glb_path))
        except Exception:
            return cls._failed_metrics(file_size)

        if gltf is None or not gltf.meshes:
            return cls._failed_metrics(file_size)

        accessors = gltf.accessors or []
        mesh_count = len(gltf.meshes)
        material_count = len(gltf.materials or [])
        vertex_count = 0
        triangle_count = 0

        min_xyz = [float("inf"), float("inf"), float("inf")]
        max_xyz = [float("-inf"), float("-inf"), float("-inf")]
        has_bounds = False

        for mesh in gltf.meshes:
            for prim in mesh.primitives or []:
                pos_idx = getattr(prim.attributes, "POSITION", None)
                prim_verts = 0
                if pos_idx is not None and 0 <= pos_idx < len(accessors):
                    pos_acc = accessors[pos_idx]
                    prim_verts = int(pos_acc.count or 0)
                    vertex_count += prim_verts
                    if (
                        pos_acc.min is not None
                        and pos_acc.max is not None
                        and len(pos_acc.min) >= 3
                        and len(pos_acc.max) >= 3
                    ):
                        has_bounds = True
                        for axis in range(3):
                            min_xyz[axis] = min(min_xyz[axis], float(pos_acc.min[axis]))
                            max_xyz[axis] = max(max_xyz[axis], float(pos_acc.max[axis]))

                mode = _MODE_TRIANGLES if prim.mode is None else int(prim.mode)
                if prim.indices is not None and 0 <= prim.indices < len(accessors):
                    elem_count = int(accessors[prim.indices].count or 0)
                else:
                    elem_count = prim_verts

                if mode == _MODE_TRIANGLES:
                    triangle_count += elem_count // 3
                elif mode in (_MODE_TRIANGLE_STRIP, _MODE_TRIANGLE_FAN):
                    triangle_count += max(0, elem_count - 2)

        if has_bounds:
            bbox = (
                round(max(0.0, max_xyz[0] - min_xyz[0]), 4),
                round(max(0.0, max_xyz[1] - min_xyz[1]), 4),
                round(max(0.0, max_xyz[2] - min_xyz[2]), 4),
            )
        else:
            bbox = (0.0, 0.0, 0.0)

        gate_passed = mesh_count >= 1 and vertex_count >= 3 and triangle_count >= 1
        return RawMeshMetrics(
            file_size_bytes=file_size,
            mesh_count=mesh_count,
            vertex_count=vertex_count,
            triangle_count=triangle_count,
            material_count=material_count,
            bbox_meters=bbox,
            gate_passed=gate_passed,
        )

    @staticmethod
    def _failed_metrics(file_size: int) -> RawMeshMetrics:
        return RawMeshMetrics(
            file_size_bytes=max(0, file_size),
            mesh_count=0,
            vertex_count=0,
            triangle_count=0,
            material_count=0,
            bbox_meters=(0.0, 0.0, 0.0),
            gate_passed=False,
        )
