"""Thin Wan2GP native plugin shell for WanGP 3D Asset Studio."""
from __future__ import annotations

import gc
from pathlib import Path
import sys
from typing import Any, Callable, Optional

try:
    from shared.utils.plugins import WAN2GPPlugin as _PluginBase  # type: ignore[import-not-found]
except Exception:

    class _PluginBase:  # type: ignore[no-redef]
        """Lightweight standalone fallback base when running outside Wan2GP host."""

        def __init__(self) -> None:
            self.registered_tabs: list[dict[str, Any]] = []
            self._globals: dict[str, Any] = {}

        def add_tab(
            self,
            *,
            tab_id: str,
            label: str,
            component_constructor: Callable[[], Any],
        ) -> None:
            self.registered_tabs.append(
                {
                    "tab_id": tab_id,
                    "label": label,
                    "component_constructor": component_constructor,
                }
            )

        def request_global(self, name: str) -> Any:
            return self._globals.get(name)


from plugin_app.controller import StudioController, create_studio_router
from plugin_app.frontend import STATIC_DIR, build_studio_tab

_REPO_ROOT = Path(__file__).resolve().parent


class WanGP3DStudioPlugin(_PluginBase):
    """Wan2GP 原生外掛薄殼：僅負責接線 VRAM 釋放回呼、註冊 Gradio 分頁與掛載 API 路由。"""

    def __init__(
        self,
        runtime_env_path: Optional[Path] = None,
        presets_path: Optional[Path] = None,
    ) -> None:
        super().__init__()
        env_path = runtime_env_path or self._default_env_path()
        pre_path = presets_path or (_REPO_ROOT / "configs" / "presets.yaml")
        self.vram_release_hook = self._build_vram_release_hook()
        self.controller = StudioController.from_config_files(
            runtime_env_path=env_path,
            presets_path=pre_path,
            vram_release_hook=self.vram_release_hook,
        )

    @staticmethod
    def _default_env_path() -> Path:
        local_cfg = _REPO_ROOT / "configs" / "runtime_env.yaml"
        if local_cfg.is_file():
            return local_cfg
        return _REPO_ROOT / "configs" / "runtime_env.example.yaml"

    def _build_vram_release_hook(self) -> Callable[[], None]:
        def _release() -> None:
            for global_name in ("unload_model", "free_vram"):
                hook = self.request_global(global_name)
                if callable(hook):
                    hook()
            gc.collect()
            torch_mod = sys.modules.get("torch")
            if torch_mod is not None and hasattr(torch_mod, "cuda"):
                if torch_mod.cuda.is_available():
                    torch_mod.cuda.empty_cache()

        return _release

    def setup_ui(self) -> None:
        self.add_tab(
            tab_id="wangp_3d_studio",
            label="3D Asset Studio",
            component_constructor=lambda: build_studio_tab(self.controller),
        )

    def mount_routes(self, fastapi_app: Any) -> None:
        fastapi_app.include_router(create_studio_router(self.controller, STATIC_DIR))
