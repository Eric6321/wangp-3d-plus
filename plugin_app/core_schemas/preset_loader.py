"""YAML configuration loaders and per-stage runtime path checkers."""
from __future__ import annotations

from pathlib import Path

import yaml

from .configs import CategoryPresetConfig, PresetsFileConfig, RuntimeEnvConfig
from .enums import AssetCategory, PipelineStage

_STAGE_REQUIRED_PATH_FIELDS: dict[PipelineStage, tuple[str, ...]] = {
    PipelineStage.STAGE1_GENERATE: (),
    PipelineStage.STAGE2_OPTIMIZE: (
        "blender_exe",
        "lowpoly_remesher_root",
        "engine_scripts_root",
    ),
    PipelineStage.STAGE3_RIG: (
        "unirig_python_exe",
        "unirig_repo_root",
        "blender_exe",
        "engine_scripts_root",
    ),
    PipelineStage.STAGE4B_GODOT_LOD: (
        "godot_exe",
        "godot_sandbox_project",
    ),
}


class PresetLoader:
    """載入並驗證 runtime_env.yaml 與 presets.yaml，並提供各階段路徑存在性檢查。"""

    @staticmethod
    def load_runtime_env(path: Path) -> RuntimeEnvConfig:
        """純 Schema 載入驗證，不因本機尚未安裝某外部工具而拒絕載入。"""
        file_path = Path(path)
        raw = yaml.safe_load(file_path.read_text(encoding="utf-8"))
        return RuntimeEnvConfig.model_validate(raw)

    @staticmethod
    def load_presets(path: Path) -> PresetsFileConfig:
        file_path = Path(path)
        raw = yaml.safe_load(file_path.read_text(encoding="utf-8"))
        return PresetsFileConfig.model_validate(raw)

    @staticmethod
    def get_category_preset(
        presets: PresetsFileConfig,
        category: AssetCategory,
    ) -> CategoryPresetConfig:
        if category not in presets.presets:
            raise KeyError(f"presets.yaml 未定義資產分類: {category.value}")
        return presets.presets[category]

    @staticmethod
    def check_runtime_paths(env_cfg: RuntimeEnvConfig) -> dict[str, bool]:
        """檢查 RuntimeEnvConfig.paths 內所有路徑欄位在本機的存在性。"""
        results: dict[str, bool] = {}
        for field_name in type(env_cfg.paths).model_fields:
            value = getattr(env_cfg.paths, field_name)
            results[field_name] = value.exists() if isinstance(value, Path) else False
        return results

    @staticmethod
    def require_paths_for_stage(
        env_cfg: RuntimeEnvConfig,
        stage: PipelineStage,
    ) -> list[str]:
        """回傳指定階段缺少的必要路徑欄位名稱清單。"""
        required_fields = _STAGE_REQUIRED_PATH_FIELDS.get(stage, ())
        missing: list[str] = []
        for field_name in required_fields:
            value = getattr(env_cfg.paths, field_name, None)
            if not isinstance(value, Path) or not value.exists():
                missing.append(field_name)
        return missing
