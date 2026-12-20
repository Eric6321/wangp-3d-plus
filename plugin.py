"""Thin Wan2GP native plugin shell for WanGP 3D Asset Studio (zero-intrusion host integration)."""
from __future__ import annotations

import gc
from pathlib import Path
import sys
import threading
from typing import Any, Callable, Optional

from fastapi import FastAPI

try:
    from shared.utils.plugins import WAN2GPPlugin as _PluginBase  # type: ignore[import-not-found]
    _IN_WAN2GP_HOST = True
except Exception:
    _IN_WAN2GP_HOST = False

    class _PluginBase:  # type: ignore[no-redef]
        """Lightweight standalone fallback base when running outside Wan2GP host."""

        def __init__(self) -> None:
            self.tabs: dict[str, Any] = {}
            self.registered_tabs: list[dict[str, Any]] = []
            self.registered_web_apps: list[tuple[str, Callable[[], Any]]] = []
            self._component_requests: list[str] = []
            self._global_requests: list[str] = []

        def add_tab(
            self,
            *,
            tab_id: str,
            label: str,
            component_constructor: Callable[..., Any],
            position: int = -1,
            icon: Optional[str] = None,
        ) -> None:
            self.registered_tabs.append(
                {
                    "tab_id": tab_id,
                    "label": label,
                    "component_constructor": component_constructor,
                    "position": position,
                    "icon": icon,
                }
            )
            self.tabs[tab_id] = self.registered_tabs[-1]

        def request_component(self, component_id: str) -> None:
            if component_id not in self._component_requests:
                self._component_requests.append(component_id)

        def request_global(self, global_name: str) -> None:
            if global_name not in self._global_requests:
                self._global_requests.append(global_name)

        def register_web_app(self, path: str, factory: Callable[[], Any]) -> None:
            self.registered_web_apps.append((path, factory))


from plugin_app.adapters import (
    DeepyPromptPlanner,
    build_3d_task_settings as build_wan2gp_task_settings,
    run_wan2gp_stage1_pipeline,
    select_generated_glb,
)
from plugin_app.controller import StudioController, create_studio_router
from plugin_app.core_schemas import Stage1Config
from plugin_app.frontend import STATIC_DIR, build_studio_tab

_REPO_ROOT = Path(__file__).resolve().parent
PLUGIN_TAB_ID = "wangp_3d_studio"
PLUGIN_LABEL = "3D Asset Studio"
WEB_APP_PATH = "/studio_3d"


def _create_host_deepy_planner() -> DeepyPromptPlanner:
    """Bind Wan2GP stateless shared.prompt_enhancer.in_process if running inside host."""
    try:
        from shared.prompt_enhancer import in_process as _deepy_in_process  # type: ignore[import-not-found]

        return DeepyPromptPlanner(
            enhance_fn=_deepy_in_process.enhance,
            available_fn=_deepy_in_process.available,
        )
    except Exception:
        return DeepyPromptPlanner()


class WanGP3DStudioPlugin(_PluginBase):
    """Wan2GP 原生外掛薄殼：對接官方 process_locks、Deepy in_process、register_web_app 與 add_tab。"""

    def __init__(
        self,
        runtime_env_path: Optional[Path] = None,
        presets_path: Optional[Path] = None,
    ) -> None:
        super().__init__()
        self.name = "WanGP 3D Asset Studio"
        self.version = "1.0.0"
        self._host_gpu_acquired = False
        self._api_session: Any = None
        self.planner = _create_host_deepy_planner()

        env_path = runtime_env_path or self._default_env_path()
        pre_path = presets_path or (_REPO_ROOT / "configs" / "presets.yaml")

        self.vram_release_hook = self._acquire_host_gpu
        self.vram_restore_hook = self._release_host_gpu
        self.controller = StudioController.from_config_files(
            runtime_env_path=env_path,
            presets_path=pre_path,
            vram_release_hook=self.vram_release_hook,
            vram_restore_hook=self.vram_restore_hook,
            generate_fn=self._generate_with_wan2gp,
            planner=self.planner,
        )

    @staticmethod
    def _default_env_path() -> Path:
        local_cfg = _REPO_ROOT / "configs" / "runtime_env.yaml"
        if local_cfg.is_file():
            return local_cfg
        return _REPO_ROOT / "configs" / "runtime_env.example.yaml"

    def _get_host_state_dict(self) -> Optional[dict[str, Any]]:
        state_obj = getattr(self, "state", None)
        if state_obj is None:
            return None
        val = getattr(state_obj, "value", state_obj)
        return val if isinstance(val, dict) else None

    @staticmethod
    def _cuda_vram_stats_mb() -> Optional[tuple[float, float]]:
        torch_mod = sys.modules.get("torch")
        if torch_mod is not None and hasattr(torch_mod, "cuda") and torch_mod.cuda.is_available():
            try:
                alloc = torch_mod.cuda.memory_allocated() / (1024 * 1024)
                resv = torch_mod.cuda.memory_reserved() / (1024 * 1024)
                return round(alloc, 1), round(resv, 1)
            except Exception:
                return None
        return None

    def _acquire_host_gpu(self) -> None:
        before = self._cuda_vram_stats_mb()
        state_dict = self._get_host_state_dict()
        if state_dict is not None:
            try:
                from shared.utils.process_locks import acquire_GPU_ressources  # type: ignore[import-not-found]

                acquire_GPU_ressources(state_dict, PLUGIN_TAB_ID, PLUGIN_LABEL)
                self._host_gpu_acquired = True
            except Exception:
                self._host_gpu_acquired = False

        # Unload cached 3D texturer/refiner extensions (e.g. hunyuan3d_paint, supratex) from VRAM
        try:
            from shared.utils import offload_registry  # type: ignore[import-not-found]

            offload_registry.unload_vram()
        except Exception:
            pass

        # Unload main Wan2GP model (e.g. hunyuan3d_21_shape / z_image) via requested global
        release_model_fn = getattr(self, "release_model", None)
        if callable(release_model_fn):
            try:
                release_model_fn()
            except Exception:
                pass

        gc.collect()
        torch_mod = sys.modules.get("torch")
        if torch_mod is not None and hasattr(torch_mod, "cuda") and torch_mod.cuda.is_available():
            try:
                torch_mod.cuda.empty_cache()
                if hasattr(torch_mod.cuda, "ipc_collect"):
                    torch_mod.cuda.ipc_collect()
            except Exception:
                pass
        after = self._cuda_vram_stats_mb()
        if before is not None or after is not None:
            print(f"[3D Asset Studio][VRAM] before={before} MB -> after={after} MB", flush=True)

    def _release_host_gpu(self) -> None:
        if not self._host_gpu_acquired:
            return
        self._host_gpu_acquired = False
        state_dict = self._get_host_state_dict()
        if state_dict is not None:
            try:
                from shared.utils.process_locks import release_GPU_ressources  # type: ignore[import-not-found]

                release_GPU_ressources(state_dict, PLUGIN_TAB_ID)
            except Exception:
                pass

    def _generate_with_wan2gp(
        self,
        config: Stage1Config,
        dest_glb: Path,
        cancel_event: threading.Event,
        on_log: Optional[Callable[[str], None]],
    ) -> Path:
        if self._api_session is None or not hasattr(self._api_session, "submit_task"):
            raise RuntimeError(
                "Wan2GP api_session 未就緒（請於 Wan2GP 介面內開啟，或將 Stage 1 切換為 external_import 匯入既有 .glb）"
            )
        return run_wan2gp_stage1_pipeline(
            config=config,
            dest_glb=dest_glb,
            cancel_event=cancel_event,
            on_log=on_log,
            submit_task_fn=self._api_session.submit_task,
            planner=self.planner,
        )

    def _create_web_app(self) -> FastAPI:
        app = FastAPI(title="WanGP 3D Asset Studio API")
        app.include_router(create_studio_router(self.controller, STATIC_DIR))
        return app

    def _create_ui(self, api_session: Any = None) -> dict[str, Any]:
        self._api_session = api_session
        return build_studio_tab(self.controller, api_base_url=WEB_APP_PATH)

    def setup_ui(self) -> None:
        self.request_component("state")
        self.request_global("release_model")
        self.add_tab(
            tab_id=PLUGIN_TAB_ID,
            label=PLUGIN_LABEL,
            component_constructor=self._create_ui,
        )
        self.register_web_app(WEB_APP_PATH, self._create_web_app)

    def mount_routes(self, fastapi_app: Any) -> None:
        """Backward-compatible helper for standalone FastAPI integration tests."""
        fastapi_app.include_router(create_studio_router(self.controller, STATIC_DIR))


__all__ = [
    "WanGP3DStudioPlugin",
    "build_wan2gp_task_settings",
    "select_generated_glb",
    "PLUGIN_TAB_ID",
    "PLUGIN_LABEL",
    "WEB_APP_PATH",
]
