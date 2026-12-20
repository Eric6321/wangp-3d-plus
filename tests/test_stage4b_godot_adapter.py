"""Unit tests for Module 6: GodotAdapter log parsing, error mapping, and publish templates."""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import threading
from typing import Callable, Literal, Mapping, Optional, Sequence

from plugin_app.adapters import GodotAdapter
from plugin_app.adapters.base import LogCallback
from plugin_app.core_schemas import (
    AssetCategory,
    AssetManifest,
    BlenderRuntimeConfig,
    ExecutionConfig,
    GodotRuntimeConfig,
    PathsConfig,
    RuntimeEnvConfig,
    Stage4BConfig,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
_PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


@dataclass(frozen=True)
class _FakeRunResult:
    exit_code: int
    duration_sec: float
    status: Literal["completed", "timeout", "cancelled"]
    pid: int = 55555


class _SequenceRunner:
    def __init__(self, handlers: list[Callable[[Sequence[str], Path], _FakeRunResult]]) -> None:
        self._handlers = list(handlers)
        self.calls: list[list[str]] = []

    def run(
        self,
        cmd: Sequence[str],
        cwd: Path,
        log_file: Path,
        timeout_sec: float,
        cancel_event: threading.Event,
        on_log: Optional[LogCallback] = None,
        env_overrides: Optional[Mapping[str, str]] = None,
    ) -> _FakeRunResult:
        self.calls.append(list(cmd))
        log_file.parent.mkdir(parents=True, exist_ok=True)
        handler = self._handlers.pop(0)
        return handler(cmd, log_file)

    def kill_process_tree(self, pid: int) -> None:
        pass


def _make_env(tmp_path: Path) -> RuntimeEnvConfig:
    godot_exe = tmp_path / "godot_console.exe"
    godot_exe.write_bytes(b"stub")
    sandbox = tmp_path / "godot_sandbox"
    (sandbox / "staging").mkdir(parents=True, exist_ok=True)
    (sandbox / "project.godot").write_text("config_version=5\n", encoding="utf-8")

    return RuntimeEnvConfig(
        paths=PathsConfig(
            workspaces_root=tmp_path / "workspaces",
            engine_scripts_root=REPO_ROOT / "engine_scripts",
            lowpoly_remesher_root=tmp_path / "lowpoly_remesher",
            blender_exe=tmp_path / "blender.exe",
            unirig_python_exe=tmp_path / "python.exe",
            unirig_repo_root=tmp_path / "UniRig",
            godot_exe=godot_exe,
            godot_sandbox_project=sandbox,
        ),
        execution=ExecutionConfig(stage4b_timeout_sec=60),
        blender_runtime=BlenderRuntimeConfig(),
        godot_runtime=GodotRuntimeConfig(offscreen_position=(-32000, -32000)),
    )


def _write_pass2_artifacts(
    out_dir: Path,
    slug: str,
    distances: list[float],
    tris_list: list[int],
    *,
    write_pngs: bool = True,
    all_non_black: bool = True,
    monotonic: bool = True,
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    snaps = []
    for d, tris in zip(distances, tris_list):
        tag = str(int(d))
        if write_pngs:
            (out_dir / f"{slug}_lod_{tag}m_shaded.png").write_bytes(_PNG_BYTES)
            (out_dir / f"{slug}_lod_{tag}m_wire.png").write_bytes(_PNG_BYTES)
        snaps.append(
            {
                "distance_m": d,
                "shaded_png_rel": f"04_godot_verify/{slug}_lod_{tag}m_shaded.png",
                "wireframe_png_rel": f"04_godot_verify/{slug}_lod_{tag}m_wire.png",
                "rendered_triangles": tris,
                "reduction_ratio": round(max(0.0, 1.0 - tris / max(tris_list[0], 1)), 4),
            }
        )
    report = {
        "godot_version": "4.7.2",
        "import_errors_count": 0,
        "memory_leaks_count": 0,
        "lod_threshold": 1.0,
        "base_triangles": tris_list[0],
        "bound_materials": ["Mat_Baked"],
        "snapshots": snaps,
        "lod_monotonic_decreasing": monotonic,
        "all_captures_non_black": all_non_black,
        "gate_passed": monotonic and all_non_black,
    }
    (out_dir / "lod_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


class TestGodotAdapterUnit:
    def test_pass1_import_error_and_memory_leak_return_e4001(self, tmp_path: Path) -> None:
        env_cfg = _make_env(tmp_path)
        glb = tmp_path / "model.glb"
        glb.write_bytes(b"glTF")

        def pass1_err(_cmd: Sequence[str], log_file: Path) -> _FakeRunResult:
            log_file.write_text(
                "ERROR: Failed to import res://staging/hero.glb\n"
                "WARNING: ObjectDB instances leaked at exit\n",
                encoding="utf-8",
            )
            return _FakeRunResult(exit_code=0, duration_sec=1.0, status="completed")

        runner = _SequenceRunner([pass1_err])
        adapter = GodotAdapter(env_cfg=env_cfg, runner=runner)
        res = adapter.verify_and_capture_lod(
            delivery_glb=glb,
            output_dir=tmp_path / "ws" / "04_godot_verify",
            slug="hero",
            config=Stage4BConfig(distances_m=[2.0, 15.0, 40.0]),
            cancel_event=threading.Event(),
        )
        assert res.success is False
        assert res.error_code == "E4001_GODOT_IMPORT_FAIL"
        assert res.data is not None
        assert res.data.import_errors_count >= 1
        assert res.data.memory_leaks_count >= 1
        assert len(runner.calls) == 1  # Must not invoke Pass 2

    def test_pass2_missing_png_and_black_capture_return_e4002(self, tmp_path: Path) -> None:
        env_cfg = _make_env(tmp_path)
        glb = tmp_path / "model.glb"
        glb.write_bytes(b"glTF")
        out_dir = tmp_path / "ws" / "04_godot_verify"

        def pass1_ok(_cmd: Sequence[str], log_file: Path) -> _FakeRunResult:
            log_file.write_text("Godot Engine v4.7.2\n", encoding="utf-8")
            return _FakeRunResult(exit_code=0, duration_sec=0.5, status="completed")

        # Case 1: missing PNGs
        def pass2_no_png(_cmd: Sequence[str], log_file: Path) -> _FakeRunResult:
            _write_pass2_artifacts(out_dir, "prop", [2.0, 15.0], [5000, 1500], write_pngs=False)
            return _FakeRunResult(exit_code=0, duration_sec=1.0, status="completed")

        adapter1 = GodotAdapter(env_cfg=env_cfg, runner=_SequenceRunner([pass1_ok, pass2_no_png]))
        r1 = adapter1.verify_and_capture_lod(
            glb, out_dir, "prop", Stage4BConfig(distances_m=[2.0, 15.0]), threading.Event()
        )
        assert r1.success is False
        assert r1.error_code == "E4002_CAPTURE_MISSING_PNG"

        # Case 2: all-black capture
        def pass2_black(_cmd: Sequence[str], log_file: Path) -> _FakeRunResult:
            _write_pass2_artifacts(
                out_dir, "prop", [2.0, 15.0], [5000, 1500], write_pngs=True, all_non_black=False
            )
            return _FakeRunResult(exit_code=0, duration_sec=1.0, status="completed")

        adapter2 = GodotAdapter(env_cfg=env_cfg, runner=_SequenceRunner([pass1_ok, pass2_black]))
        r2 = adapter2.verify_and_capture_lod(
            glb, out_dir, "prop", Stage4BConfig(distances_m=[2.0, 15.0]), threading.Event()
        )
        assert r2.success is False
        assert r2.error_code == "E4002_CAPTURE_MISSING_PNG"

    def test_pass2_non_reducing_lod_returns_e4003(self, tmp_path: Path) -> None:
        env_cfg = _make_env(tmp_path)
        glb = tmp_path / "model.glb"
        glb.write_bytes(b"glTF")
        out_dir = tmp_path / "ws" / "04_godot_verify"

        def pass1_ok(_cmd: Sequence[str], log_file: Path) -> _FakeRunResult:
            log_file.write_text("ok\n", encoding="utf-8")
            return _FakeRunResult(exit_code=0, duration_sec=0.5, status="completed")

        def pass2_flat(_cmd: Sequence[str], log_file: Path) -> _FakeRunResult:
            _write_pass2_artifacts(
                out_dir, "unit", [2.0, 15.0, 40.0], [5000, 5000, 5000], monotonic=False
            )
            return _FakeRunResult(exit_code=0, duration_sec=1.0, status="completed")

        adapter = GodotAdapter(env_cfg=env_cfg, runner=_SequenceRunner([pass1_ok, pass2_flat]))
        res = adapter.verify_and_capture_lod(
            glb, out_dir, "unit", Stage4BConfig(distances_m=[2.0, 15.0, 40.0]), threading.Event()
        )
        assert res.success is False
        assert res.error_code == "E4003_LOD_NOT_REDUCING"
        assert res.data is not None and res.data.gate_passed is False

    def test_timeout_and_cancel_mapping(self, tmp_path: Path) -> None:
        env_cfg = _make_env(tmp_path)
        glb = tmp_path / "model.glb"
        glb.write_bytes(b"glTF")

        def pass1_timeout(_cmd: Sequence[str], log_file: Path) -> _FakeRunResult:
            return _FakeRunResult(exit_code=-1, duration_sec=60.0, status="timeout")

        def pass1_cancel(_cmd: Sequence[str], log_file: Path) -> _FakeRunResult:
            return _FakeRunResult(exit_code=-1, duration_sec=0.2, status="cancelled")

        r_to = GodotAdapter(env_cfg=env_cfg, runner=_SequenceRunner([pass1_timeout])).verify_and_capture_lod(
            glb, tmp_path / "ws1" / "04_godot_verify", "a", Stage4BConfig(), threading.Event()
        )
        assert r_to.error_code == "E9001_STAGE_TIMEOUT"

        r_ca = GodotAdapter(env_cfg=env_cfg, runner=_SequenceRunner([pass1_cancel])).verify_and_capture_lod(
            glb, tmp_path / "ws2" / "04_godot_verify", "b", Stage4BConfig(), threading.Event()
        )
        assert r_ca.error_code == "E9002_USER_CANCELLED"

    def test_publish_to_project_renders_templates_for_prop_and_hero(self, tmp_path: Path) -> None:
        env_cfg = _make_env(tmp_path)
        adapter = GodotAdapter(env_cfg=env_cfg, runner=_SequenceRunner([]))
        src_glb = tmp_path / "delivery.glb"
        src_glb.write_bytes(b"glTF-delivery")
        project_dir = tmp_path / "target_godot_project"

        # 1. Static prop with LOD enabled
        m_prop = AssetManifest(
            asset_id="prop_crate_20261220_1111",
            asset_name="Crate",
            slug="crate",
            category=AssetCategory.PROP,
            stage4b_config=Stage4BConfig(
                disable_lod_for_export=False,
                import_template="static_prop.import.tmpl",
            ),
        )
        out_prop = adapter.publish_to_project(src_glb, m_prop, project_dir, "assets/props")
        assert out_prop == project_dir / "assets" / "props" / "crate.glb"
        assert out_prop.is_file()
        imp_prop = (project_dir / "assets" / "props" / "crate.glb.import").read_text(encoding="utf-8")
        assert 'source_file="res://assets/props/crate.glb"' in imp_prop
        assert "meshes/generate_lods=true" in imp_prop
        assert "{{" not in imp_prop and "}}" not in imp_prop

        # 2. Hero character with LOD disabled for export
        m_hero = AssetManifest(
            asset_id="hero_knight_20261220_2222",
            asset_name="Knight",
            slug="knight",
            category=AssetCategory.HERO,
            stage4b_config=Stage4BConfig(
                disable_lod_for_export=True,
                import_template="rigged_character.import.tmpl",
            ),
        )
        out_hero = adapter.publish_to_project(src_glb, m_hero, project_dir, "assets/heroes")
        assert out_hero.is_file()
        imp_hero = (project_dir / "assets" / "heroes" / "knight.glb.import").read_text(encoding="utf-8")
        assert 'source_file="res://assets/heroes/knight.glb"' in imp_hero
        assert "meshes/generate_lods=false" in imp_hero
        assert "animation/import=true" in imp_hero
        assert "{{" not in imp_hero and "}}" not in imp_hero
