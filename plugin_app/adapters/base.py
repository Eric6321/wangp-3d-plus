"""Pure abstract port interfaces (ABC) for external 3D engine adapters."""
from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
import threading
from typing import Callable, Literal, Mapping, Optional, Protocol, Sequence

from plugin_app.core_schemas import (
    AdapterResult,
    AssetManifest,
    GodotLodReport,
    RawMeshMetrics,
    RigReport,
    Stage1Config,
    Stage2Config,
    Stage2MetricsReport,
    Stage3Config,
    Stage4BConfig,
)

LogCallback = Callable[[str], None]


class ISubprocessResult(Protocol):
    """子程序執行結果抽象協定（解耦 adapters 與 job_orchestrator）。"""

    @property
    def exit_code(self) -> int: ...

    @property
    def duration_sec(self) -> float: ...

    @property
    def status(self) -> Literal["completed", "timeout", "cancelled"]: ...

    @property
    def pid(self) -> int: ...


class ISubprocessRunner(Protocol):
    """子程序執行器抽象協定，由外部注入實作（如 SubprocessRunner）。"""

    def run(
        self,
        cmd: Sequence[str],
        cwd: Path,
        log_file: Path,
        timeout_sec: float,
        cancel_event: threading.Event,
        on_log: Optional[LogCallback] = None,
        env_overrides: Optional[Mapping[str, str]] = None,
    ) -> ISubprocessResult: ...

    def kill_process_tree(self, pid: int) -> None: ...


class IModelSourceAdapter(ABC):
    """Stage 1 抽象介面：從 WanGP 生成或外部匯入取得原始高模並完成 Gate 0 體檢。"""

    @abstractmethod
    def acquire_raw_model(
        self,
        workspace_dir: Path,
        slug: str,
        config: Stage1Config,
        cancel_event: threading.Event,
        on_log: Optional[LogCallback] = None,
    ) -> AdapterResult[tuple[Path, RawMeshMetrics]]:
        """取得原始高模 .glb 與 Gate 0 RawMeshMetrics。"""


class IBlenderAdapter(ABC):
    """Blender 4.2.1 抽象介面：涵蓋 Stage 2 烘焙、Stage 3b 標準化與手動精修接力。"""

    @abstractmethod
    def run_retopo_and_bake(
        self,
        raw_glb: Path,
        output_dir: Path,
        slug: str,
        config: Stage2Config,
        cancel_event: threading.Event,
        on_log: Optional[LogCallback] = None,
    ) -> AdapterResult[tuple[Path, Path, Stage2MetricsReport]]:
        """執行重拓撲與 PBR 烘焙，回傳 (baked_glb, work_blend, Stage2MetricsReport)。"""

    @abstractmethod
    def normalize_rigged_asset(
        self,
        rigged_raw_fbx: Path,
        baked_glb: Path,
        output_glb: Path,
        report_json: Path,
        engine_used: str,
        seed_used: int,
        cancel_event: threading.Event,
        on_log: Optional[LogCallback] = None,
        preserve_textures: bool = True,
    ) -> AdapterResult[RigReport]:
        """純 CPU 無頭標準化 UniRig 輸出，回補貼圖並執行 Gate 2 驗收。"""

    @abstractmethod
    def verify_manual_rig_glb(
        self,
        rigged_glb: Path,
        report_json: Path,
        cancel_event: threading.Event,
        on_log: Optional[LogCallback] = None,
    ) -> AdapterResult[RigReport]:
        """人工於 Blender/ARP 精修回存後重跑 Gate 2 骨架與貼圖驗收。"""

    @abstractmethod
    def launch_manual_edit_gui(
        self,
        work_blend: Path,
        target_export_glb: Path,
    ) -> int:
        """非阻塞啟動 Blender GUI 供人工精修（不佔用 GPU_LOCK），回傳進程 PID。"""


class IRiggerAdapter(ABC):
    """Stage 3a 抽象介面：AI 自動骨架與蒙皮權重推論引擎。"""

    @abstractmethod
    def predict_rig_and_skin(
        self,
        lowpoly_glb: Path,
        output_dir: Path,
        slug: str,
        config: Stage3Config,
        cancel_event: threading.Event,
        on_log: Optional[LogCallback] = None,
    ) -> AdapterResult[Path]:
        """於獨立環境執行骨架與權重推論，回傳原始綁定檔路徑（如 rigged_raw.fbx）。"""


class IGodotAdapter(ABC):
    """Stage 4B 抽象介面：Godot 4 兩段式實機 LOD 驗收與單鍵發佈。"""

    @abstractmethod
    def verify_and_capture_lod(
        self,
        delivery_glb: Path,
        output_dir: Path,
        slug: str,
        config: Stage4BConfig,
        cancel_event: threading.Event,
        on_log: Optional[LogCallback] = None,
    ) -> AdapterResult[GodotLodReport]:
        """執行 Pass 1 無頭匯入與 Pass 2 離屏截圖，回傳 Gate 3 GodotLodReport。"""

    @abstractmethod
    def publish_to_project(
        self,
        delivery_glb: Path,
        manifest: AssetManifest,
        target_project_dir: Path,
        relative_subdir: str = "assets/generated",
    ) -> Path:
        """複製最終交付 .glb 並生成對應 .import 檔至目標遊戲專案，回傳發佈路徑。"""


__all__ = [
    "LogCallback",
    "ISubprocessResult",
    "ISubprocessRunner",
    "IModelSourceAdapter",
    "IBlenderAdapter",
    "IRiggerAdapter",
    "IGodotAdapter",
]
