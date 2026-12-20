"""Unit tests for Module 1: plugin_app.core_schemas."""
from __future__ import annotations

import logging
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from plugin_app.core_schemas import (
    AdapterResult,
    ArtifactPaths,
    AssetCategory,
    AssetManifest,
    AssetSummary,
    BlenderRuntimeConfig,
    CategoryPresetConfig,
    ExecutionConfig,
    GodotLodReport,
    GodotRuntimeConfig,
    JobStatus,
    ManifestRepository,
    PathsConfig,
    PipelineStage,
    PresetLoader,
    PresetsFileConfig,
    RawMeshMetrics,
    RigReport,
    RuntimeEnvConfig,
    Stage1Config,
    Stage2Config,
    Stage2MetricsReport,
    Stage3Config,
    Stage4BConfig,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
ASSET_ID_PATTERN = re.compile(r"^(prop|building|unit|hero|creature)_[a-z0-9_]+_\d{8}_[0-9a-f]{4}$")


def _build_env_config(base: Path, *, create_dirs: set[str] | None = None) -> RuntimeEnvConfig:
    create_dirs = create_dirs or set()
    path_map = {
        "workspaces_root": base / "workspaces",
        "engine_scripts_root": base / "engine_scripts",
        "lowpoly_remesher_root": base / "lowpoly_remesher",
        "blender_exe": base / "blender.exe",
        "unirig_python_exe": base / "unirig_python.exe",
        "unirig_repo_root": base / "UniRig",
        "godot_exe": base / "godot.exe",
        "godot_sandbox_project": base / "godot_sandbox",
        "default_publish_target": base / "wc4",
    }
    for key in create_dirs:
        target = path_map[key]
        if target.suffix == ".exe":
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"stub")
        else:
            target.mkdir(parents=True, exist_ok=True)

    return RuntimeEnvConfig(
        paths=PathsConfig(**path_map),
        execution=ExecutionConfig(),
        blender_runtime=BlenderRuntimeConfig(),
        godot_runtime=GodotRuntimeConfig(),
    )


class TestYamlPresetLoading:
    def test_load_real_runtime_env_example(self) -> None:
        env_cfg = PresetLoader.load_runtime_env(REPO_ROOT / "configs" / "runtime_env.example.yaml")
        assert env_cfg.paths.workspaces_root == Path("D:/wangp-3d-plus/workspaces")
        assert env_cfg.blender_runtime.compute_device == "OPTIX"
        assert env_cfg.execution.stage2_timeout_sec == 300
        assert env_cfg.godot_runtime.offscreen_position == (-32000, -32000)

    def test_load_real_presets_all_five_categories(self) -> None:
        presets_cfg = PresetLoader.load_presets(REPO_ROOT / "configs" / "presets.yaml")
        assert presets_cfg.schema_version == "1.0"
        assert len(presets_cfg.remesh_fallback_order) == 3

        for category in AssetCategory:
            preset = PresetLoader.get_category_preset(presets_cfg, category)
            assert preset.display_name
            assert preset.stage2.budget_max_triangles >= 500
            assert len(preset.stage4b.distances_m) >= 2
            assert preset.stage4b.import_template.endswith(".import.tmpl")

        assert PresetLoader.get_category_preset(presets_cfg, AssetCategory.PROP).stage3.enabled is False
        assert PresetLoader.get_category_preset(presets_cfg, AssetCategory.HERO).stage3.enabled is True


class TestContractNegativeValidation:
    @pytest.mark.parametrize(
        "factory",
        [
            lambda: Stage1Config(unknown_field=1),
            lambda: Stage2Config(unknown_field=1),
            lambda: Stage3Config(unknown_field=1),
            lambda: Stage4BConfig(unknown_field=1),
            lambda: ExecutionConfig(unknown_field=1),
            lambda: BlenderRuntimeConfig(unknown_field=1),
            lambda: GodotRuntimeConfig(unknown_field=1),
            lambda: CategoryPresetConfig(
                display_name="X",
                stage2=Stage2Config(),
                stage3=Stage3Config(),
                stage4b=Stage4BConfig(),
                extra_key=True,
            ),
            lambda: PresetsFileConfig(
                remesh_fallback_order=[],
                presets={},
                extra_key=True,
            ),
        ],
    )
    def test_extra_fields_forbidden(self, factory) -> None:
        with pytest.raises(ValidationError):
            factory()

    def test_runtime_env_config_is_frozen(self, tmp_path: Path) -> None:
        env_cfg = _build_env_config(tmp_path)
        with pytest.raises(ValidationError):
            env_cfg.paths = env_cfg.paths  # type: ignore[misc]
        with pytest.raises(ValidationError):
            env_cfg.paths.blender_exe = tmp_path / "other.exe"  # type: ignore[misc]

    def test_stage1_external_import_requires_source_path(self) -> None:
        with pytest.raises(ValidationError):
            Stage1Config(mode="external_import")

        valid = Stage1Config(mode="external_import", external_source_path=Path("foo.glb"))
        assert valid.external_source_path == Path("foo.glb")

    @pytest.mark.parametrize(
        "bad_distances",
        [
            [15.0, 15.0],
            [2.0, 15.0, 15.0],
            [10.0],
            [],
            [0.0, 10.0],
            [-2.0, 10.0],
        ],
    )
    def test_stage4b_invalid_distances_rejected(self, bad_distances: list[float]) -> None:
        with pytest.raises(ValidationError):
            Stage4BConfig(distances_m=bad_distances)

    def test_stage4b_distances_sorted_automatically(self) -> None:
        cfg = Stage4BConfig(distances_m=[40.0, 2.0, 15.0])
        assert cfg.distances_m == [2.0, 15.0, 40.0]

    def test_failed_gate_reports_allow_zero_counts(self) -> None:
        r0 = RawMeshMetrics(
            file_size_bytes=0,
            mesh_count=0,
            vertex_count=0,
            triangle_count=0,
            material_count=0,
            bbox_meters=(0.0, 0.0, 0.0),
            gate_passed=False,
        )
        r1 = Stage2MetricsReport(
            triangle_count=0,
            vertex_count=0,
            budget_limit=5500,
            uv_channels=0,
            origin_bottom_offset_m=0.0,
            albedo_non_black=False,
            normal_non_black=False,
            roughness_non_black=False,
            texture_resolution=(1024, 1024),
            gate_passed=False,
        )
        r2 = RigReport(
            engine_used="unirig",
            seed_used=42,
            bone_count=0,
            root_bone_names=[],
            unskinned_vertex_ratio=1.0,
            textures_preserved=False,
            gate_passed=False,
        )
        r3 = GodotLodReport(
            godot_version="4.7.2",
            import_errors_count=1,
            memory_leaks_count=0,
            lod_threshold=1.0,
            base_triangles=0,
            lod_monotonic_decreasing=False,
            gate_passed=False,
        )

        assert RawMeshMetrics.model_validate_json(r0.model_dump_json()).gate_passed is False
        assert Stage2MetricsReport.model_validate_json(r1.model_dump_json()).triangle_count == 0
        assert RigReport.model_validate_json(r2.model_dump_json()).bone_count == 0
        assert GodotLodReport.model_validate_json(r3.model_dump_json()).base_triangles == 0


class TestAssetManifestRouting:
    def test_active_delivery_glb_branching(self) -> None:
        base_artifacts = ArtifactPaths(
            lowpoly_baked_glb="02_baked/knight_baked.glb",
            rigged_final_glb="03_rigged/knight_rigged.glb",
        )

        # 未啟用骨架 -> lowpoly_baked_glb
        m_static = AssetManifest(
            asset_id="prop_crate_20261220_abcd",
            asset_name="Crate",
            slug="crate",
            category=AssetCategory.PROP,
            stage3_config=Stage3Config(enabled=False),
            artifacts=base_artifacts,
        )
        assert m_static.active_delivery_glb() == "02_baked/knight_baked.glb"

        # 啟用骨架且已產出 -> rigged_final_glb
        m_rigged = AssetManifest(
            asset_id="hero_knight_20261220_abcd",
            asset_name="Knight",
            slug="knight",
            category=AssetCategory.HERO,
            stage3_config=Stage3Config(enabled=True),
            artifacts=base_artifacts,
        )
        assert m_rigged.active_delivery_glb() == "03_rigged/knight_rigged.glb"

        # 啟用骨架但尚未產出 -> 回退 lowpoly_baked_glb
        m_pending_rig = AssetManifest(
            asset_id="hero_knight_20261220_abce",
            asset_name="Knight Pending",
            slug="knight_pending",
            category=AssetCategory.HERO,
            stage3_config=Stage3Config(enabled=True),
            artifacts=ArtifactPaths(lowpoly_baked_glb="02_baked/knight_baked.glb"),
        )
        assert m_pending_rig.active_delivery_glb() == "02_baked/knight_baked.glb"

        result = AdapterResult[AssetSummary](
            success=True,
            data=AssetSummary.from_manifest(m_rigged),
        )
        assert result.data is not None
        assert result.data.active_glb_rel == "03_rigged/knight_rigged.glb"


class TestManifestRepository:
    @pytest.mark.parametrize(
        ("raw_name", "expected_slug"),
        [
            ("Vampire Knight!! #01", "vampire_knight_01"),
            ("  ---Iron__Sword---  ", "iron_sword"),
            ("吸血鬼騎士", "asset"),
            ("!!!@@@###", "asset"),
            ("角色 Hero-02 測試", "hero_02"),
        ],
    )
    def test_sanitize_slug(self, raw_name: str, expected_slug: str) -> None:
        assert ManifestRepository.sanitize_slug(raw_name) == expected_slug

    def test_generate_asset_id_format(self) -> None:
        fixed_now = datetime(2026, 12, 20, 12, 0, 0, tzinfo=timezone.utc)
        asset_id, slug = ManifestRepository.generate_asset_id(
            category=AssetCategory.HERO,
            name="Vampire Knight",
            now=fixed_now,
        )
        assert slug == "vampire_knight"
        assert ASSET_ID_PATTERN.match(asset_id)
        assert asset_id.startswith("hero_vampire_knight_20261220_")

    def test_create_workspace_and_save_atomic_roundtrip(self, tmp_path: Path) -> None:
        repo = ManifestRepository(tmp_path / "workspaces")
        manifest = repo.create_workspace(
            asset_name="吸血鬼領主",
            category=AssetCategory.HERO,
            stage3_config=Stage3Config(enabled=True),
        )

        assert manifest.slug == "asset"
        assert ASSET_ID_PATTERN.match(manifest.asset_id)

        ws_dir = repo.workspace_dir(manifest.asset_id)
        for sub in ("logs", "01_raw", "02_baked", "03_rigged", "04_godot_verify"):
            assert (ws_dir / sub).is_dir()

        mf_file = repo.manifest_path(manifest.asset_id)
        assert mf_file.is_file()
        assert not (ws_dir / "asset_manifest.json.tmp").exists()

        # 更新並原子寫入
        manifest.status = JobStatus.OPTIMIZED
        manifest.artifacts.lowpoly_baked_glb = "02_baked/asset_baked.glb"
        repo.save_atomic(manifest)

        assert not (ws_dir / "asset_manifest.json.tmp").exists()
        reloaded = repo.load(manifest.asset_id)
        assert reloaded.status == JobStatus.OPTIMIZED
        assert reloaded.artifacts.lowpoly_baked_glb == "02_baked/asset_baked.glb"

    def test_load_missing_raises_file_not_found(self, tmp_path: Path) -> None:
        repo = ManifestRepository(tmp_path / "workspaces")
        with pytest.raises(FileNotFoundError):
            repo.load("prop_missing_20261220_0000")

    def test_list_summaries_sorted_desc_and_corrupted_resilience(
        self,
        tmp_path: Path,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        repo = ManifestRepository(tmp_path / "workspaces")
        older = repo.create_workspace(asset_name="Old Barrel", category=AssetCategory.PROP)
        time.sleep(0.02)
        newer = repo.create_workspace(asset_name="New Knight", category=AssetCategory.HERO)

        # 刻意建立損毀目錄
        broken_dir = repo.workspaces_root / "prop_broken_20261220_dead"
        broken_dir.mkdir(parents=True, exist_ok=True)
        (broken_dir / "asset_manifest.json").write_text("{ invalid json", encoding="utf-8")

        with caplog.at_level(logging.WARNING):
            summaries = repo.list_summaries()

        assert [s.asset_id for s in summaries] == [newer.asset_id, older.asset_id]
        assert any("prop_broken_20261220_dead" in rec.message for rec in caplog.records)


class TestPresetLoaderRuntimeChecks:
    def test_check_runtime_paths_and_require_paths_for_stage(self, tmp_path: Path) -> None:
        env_partial = _build_env_config(
            tmp_path,
            create_dirs={"blender_exe", "lowpoly_remesher_root", "engine_scripts_root"},
        )
        status = PresetLoader.check_runtime_paths(env_partial)
        assert status["blender_exe"] is True
        assert status["lowpoly_remesher_root"] is True
        assert status["godot_exe"] is False
        assert status["unirig_python_exe"] is False

        assert PresetLoader.require_paths_for_stage(env_partial, PipelineStage.STAGE1_GENERATE) == []
        assert PresetLoader.require_paths_for_stage(env_partial, PipelineStage.STAGE2_OPTIMIZE) == []
        assert set(PresetLoader.require_paths_for_stage(env_partial, PipelineStage.STAGE3_RIG)) == {
            "unirig_python_exe",
            "unirig_repo_root",
        }
        assert set(PresetLoader.require_paths_for_stage(env_partial, PipelineStage.STAGE4B_GODOT_LOD)) == {
            "godot_exe",
            "godot_sandbox_project",
        }

        env_full = _build_env_config(
            tmp_path / "full",
            create_dirs={
                "workspaces_root",
                "engine_scripts_root",
                "lowpoly_remesher_root",
                "blender_exe",
                "unirig_python_exe",
                "unirig_repo_root",
                "godot_exe",
                "godot_sandbox_project",
                "default_publish_target",
            },
        )
        for stage in PipelineStage:
            assert PresetLoader.require_paths_for_stage(env_full, stage) == []
