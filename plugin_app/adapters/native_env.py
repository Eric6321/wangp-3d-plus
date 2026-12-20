"""Sanitized native environment builder for external Blender/Godot subprocesses."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Mapping, Optional

POLLUTED_ENV_KEYS: tuple[str, ...] = (
    "VIRTUAL_ENV",
    "PYTHONHOME",
    "PYTHONPATH",
    "CONDA_PREFIX",
    "CONDA_DEFAULT_ENV",
    "TMPDIR",
    "OPTIX_CACHE_PATH",
    "CUDA_CACHE_PATH",
    "PYTORCH_CUDA_ALLOC_CONF",
)

_POLLUTED_PATH_TOKENS: tuple[str, ...] = (
    "pinokio",
    "wan.git",
    "\\venv\\",
    "/venv/",
)


def _is_polluted_path(entry: str) -> bool:
    norm = entry.strip().lower().replace("/", "\\")
    if not norm:
        return False
    return any(tok.replace("/", "\\") in norm for tok in _POLLUTED_PATH_TOKENS)


def build_native_env_overrides(base_env: Optional[Mapping[str, str]] = None) -> dict[str, str]:
    """Build env_overrides that strip Pinokio/venv pollution for native Blender/Godot processes.

    Keys mapped to empty string '' in POLLUTED_ENV_KEYS are removed by SubprocessRunner.
    """
    src = dict(os.environ if base_env is None else base_env)
    overrides: dict[str, str] = {"PYTHONUNBUFFERED": "1"}

    for key in POLLUTED_ENV_KEYS:
        if key in src:
            overrides[key] = ""

    raw_path = src.get("PATH") or src.get("Path") or ""
    if raw_path:
        clean_parts = [p for p in raw_path.split(os.pathsep) if p and not _is_polluted_path(p)]
        overrides["PATH"] = os.pathsep.join(clean_parts)

    # Restore Windows native TEMP/TMP if Pinokio redirected them into pinokio/cache
    local_app_data = src.get("LOCALAPPDATA", "")
    native_temp = str(Path(local_app_data) / "Temp") if local_app_data else ""
    for tmp_key in ("TEMP", "TMP"):
        cur_val = src.get(tmp_key, "")
        if cur_val and _is_polluted_path(cur_val) and native_temp:
            overrides[tmp_key] = native_temp

    return overrides


def apply_env_overrides(base_env: Mapping[str, str], env_overrides: Optional[Mapping[str, str]]) -> dict[str, str]:
    """Apply env_overrides onto a copy of base_env, deleting polluted keys mapped to ''."""
    env = dict(base_env)
    if not env_overrides:
        return env
    polluted_set = set(POLLUTED_ENV_KEYS)
    for key, val in env_overrides.items():
        if key in polluted_set and val == "":
            env.pop(key, None)
        else:
            env[key] = val
    return env
