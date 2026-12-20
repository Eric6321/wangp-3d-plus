"""Module 6: Godot 4.7.2 two-pass LOD verification sandbox and project publisher adapter."""
from __future__ import annotations

import json
from pathlib import Path, PurePosixPath
import re
import shutil
import threading
from typing import Optional

from plugin_app.core_schemas import (
    AdapterResult,
    AssetManifest,
    GodotLodReport,
    LodSnapshotMetric,
    RuntimeEnvConfig,
    Stage4BConfig,
)

from .base import IGodotAdapter, ISubprocessRunner, LogCallback
from .native_env import build_native_env_overrides

_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_ERROR_RE = re.compile(r"(?:^|\s)(?:ERROR:|SCRIPT ERROR:|FAIL\b|Failed to import)", re.IGNORECASE)
_LEAK_RE = re.compile(
    r"(?:ObjectDB instances leaked|RID(?:s)? of type .* leaked|resources still in use at exit)",
    re.IGNORECASE,
)


def _format_distance_tag(distance: float) -> str:
    if abs(distance - round(distance)) < 1e-6:
        return str(int(round(distance)))
    return f"{distance:.2f}".rstrip("0").rstrip(".")


def _parse_pass1_log(log_text: str) -> tuple[int, int]:
    """Parse Godot Pass 1 headless import log for errors and memory/RID leaks."""
    errors = 0
    leaks = 0
    for line in log_text.splitlines():
        if _ERROR_RE.search(line):
            errors += 1
        if _LEAK_RE.search(line):
            leaks += 1
    return errors, leaks


def _is_valid_png(path: Path) -> bool:
    if not path.is_file() or path.stat().st_size <= len(_PNG_MAGIC):
        return False
    try:
        with open(path, "rb") as fh:
            return fh.read(len(_PNG_MAGIC)) == _PNG_MAGIC
    except OSError:
        return False


class GodotAdapter(IGodotAdapter):
    """橋接本機 Godot 4.7.2 專用沙盒進行兩段式實機 LOD 驗收與單鍵發佈。"""

    def __init__(
        self,
        env_cfg: RuntimeEnvConfig,
        runner: ISubprocessRunner,
        templates_dir: Optional[Path] = None,
    ) -> None:
        self._env_cfg = env_cfg
        self._runner = runner
        if templates_dir is not None:
            self._templates_dir = Path(templates_dir)
        else:
            candidate = env_cfg.paths.engine_scripts_root.parent / "configs" / "godot_import_templates"
            if candidate.is_dir():
                self._templates_dir = candidate
            else:
                self._templates_dir = Path(__file__).resolve().parents[2] / "configs" / "godot_import_templates"

    @staticmethod
    def _clean_sandbox_cache(sandbox_dir: Path) -> None:
        staging_dir = sandbox_dir / "staging"
        if staging_dir.is_dir():
            for item in staging_dir.iterdir():
                if item.name == ".gitkeep":
                    continue
                if item.is_dir():
                    shutil.rmtree(item, ignore_errors=True)
                else:
                    try:
                        item.unlink()
                    except OSError:
                        pass
        imported_dir = sandbox_dir / ".godot" / "imported"
        if imported_dir.is_dir():
            shutil.rmtree(imported_dir, ignore_errors=True)

    @staticmethod
    def _failed_import_report(
        *,
        lod_threshold: float,
        import_errors: int,
        memory_leaks: int,
    ) -> GodotLodReport:
        return GodotLodReport(
            godot_version="unknown",
            import_errors_count=max(0, import_errors),
            memory_leaks_count=max(0, memory_leaks),
            lod_threshold=lod_threshold,
            base_triangles=0,
            bound_materials=[],
            snapshots=[],
            lod_monotonic_decreasing=False,
            gate_passed=False,
        )

    def verify_and_capture_lod(
        self,
        delivery_glb: Path,
        output_dir: Path,
        slug: str,
        config: Stage4BConfig,
        cancel_event: threading.Event,
        on_log: Optional[LogCallback] = None,
    ) -> AdapterResult[GodotLodReport]:
        godot_exe = self._env_cfg.paths.godot_exe
        sandbox_dir = self._env_cfg.paths.godot_sandbox_project
        src_glb = Path(delivery_glb)

        if not godot_exe.is_file():
            return AdapterResult(
                success=False,
                exit_code=1,
                error_code="E4001_GODOT_IMPORT_FAIL",
                error_message=f"Godot 執行檔不存在: {godot_exe}",
            )
        if not (sandbox_dir / "project.godot").is_file():
            return AdapterResult(
                success=False,
                exit_code=1,
                error_code="E4001_GODOT_IMPORT_FAIL",
                error_message=f"Godot 沙盒專案不存在: {sandbox_dir}",
            )
        if not src_glb.is_file():
            return AdapterResult(
                success=False,
                exit_code=1,
                error_code="E4001_GODOT_IMPORT_FAIL",
                error_message=f"待驗收 GLB 不存在: {src_glb}",
            )

        out_dir = Path(output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        logs_dir = out_dir.parent / "logs"
        logs_dir.mkdir(parents=True, exist_ok=True)

        if config.clean_import_cache:
            self._clean_sandbox_cache(sandbox_dir)

        staging_dir = sandbox_dir / "staging"
        staging_dir.mkdir(parents=True, exist_ok=True)
        staged_glb = staging_dir / f"{slug}.glb"
        shutil.copy2(src_glb, staged_glb)

        # Pass 1: headless --import --quit
        import_log = logs_dir / "stage4b_godot_import.log"
        pass1_cmd = [
            str(godot_exe),
            "--headless",
            "--path",
            str(sandbox_dir),
            "--import",
            "--quit",
        ]
        native_env = build_native_env_overrides()
        pass1_res = self._runner.run(
            cmd=pass1_cmd,
            cwd=sandbox_dir,
            log_file=import_log,
            timeout_sec=float(self._env_cfg.execution.stage4b_timeout_sec),
            cancel_event=cancel_event,
            on_log=on_log,
            env_overrides=native_env,
        )

        if pass1_res.status == "timeout":
            return AdapterResult(
                success=False,
                exit_code=pass1_res.exit_code,
                duration_sec=pass1_res.duration_sec,
                error_code="E9001_STAGE_TIMEOUT",
                error_message=f"Stage 4B Pass 1 Godot 匯入逾時（>{self._env_cfg.execution.stage4b_timeout_sec}s）",
                log_path=import_log,
            )
        if pass1_res.status == "cancelled":
            return AdapterResult(
                success=False,
                exit_code=pass1_res.exit_code,
                duration_sec=pass1_res.duration_sec,
                error_code="E9002_USER_CANCELLED",
                error_message="Stage 4B Pass 1 已被使用者取消",
                log_path=import_log,
            )

        pass1_text = import_log.read_text(encoding="utf-8", errors="replace") if import_log.is_file() else ""
        import_errors, memory_leaks = _parse_pass1_log(pass1_text)
        if pass1_res.exit_code != 0 or import_errors > 0 or memory_leaks > 0:
            if pass1_res.exit_code != 0 and import_errors == 0:
                import_errors = 1
            failed_report = self._failed_import_report(
                lod_threshold=config.mesh_lod_threshold,
                import_errors=import_errors,
                memory_leaks=memory_leaks,
            )
            return AdapterResult(
                success=False,
                exit_code=pass1_res.exit_code,
                duration_sec=pass1_res.duration_sec,
                data=failed_report,
                error_code="E4001_GODOT_IMPORT_FAIL",
                error_message=(
                    f"Godot Pass 1 匯入驗收失敗：exit_code={pass1_res.exit_code}, "
                    f"errors={import_errors}, leaks={memory_leaks}"
                ),
                log_path=import_log,
            )

        # Pass 2: offscreen Forward+ windowed capture & RenderingServer telemetry
        lod_log = logs_dir / "stage4b_godot_lod.log"
        pos_x, pos_y = self._env_cfg.godot_runtime.offscreen_position
        res_w, res_h = config.resolution
        distances_csv = ",".join(str(d) for d in config.distances_m)

        pass2_cmd = [
            str(godot_exe),
            "--path",
            str(sandbox_dir),
            "--windowed",
            "--position",
            f"{pos_x},{pos_y}",
            "--resolution",
            f"{res_w}x{res_h}",
            "res://scenes/lod_inspector.tscn",
            "--",
            f"--glb=res://staging/{slug}.glb",
            f"--out={out_dir}",
            f"--slug={slug}",
            f"--distances={distances_csv}",
            f"--lod-threshold={config.mesh_lod_threshold}",
        ]
        pass2_res = self._runner.run(
            cmd=pass2_cmd,
            cwd=sandbox_dir,
            log_file=lod_log,
            timeout_sec=float(self._env_cfg.execution.stage4b_timeout_sec),
            cancel_event=cancel_event,
            on_log=on_log,
            env_overrides=native_env,
        )
        total_duration = round(pass1_res.duration_sec + pass2_res.duration_sec, 4)

        if pass2_res.status == "timeout":
            return AdapterResult(
                success=False,
                exit_code=pass2_res.exit_code,
                duration_sec=total_duration,
                error_code="E9001_STAGE_TIMEOUT",
                error_message=f"Stage 4B Pass 2 Godot 截圖逾時（>{self._env_cfg.execution.stage4b_timeout_sec}s）",
                log_path=lod_log,
            )
        if pass2_res.status == "cancelled":
            return AdapterResult(
                success=False,
                exit_code=pass2_res.exit_code,
                duration_sec=total_duration,
                error_code="E9002_USER_CANCELLED",
                error_message="Stage 4B Pass 2 已被使用者取消",
                log_path=lod_log,
            )

        report_json = out_dir / "lod_report.json"
        if pass2_res.exit_code != 0 or not report_json.is_file():
            return AdapterResult(
                success=False,
                exit_code=pass2_res.exit_code,
                duration_sec=total_duration,
                error_code="E4002_CAPTURE_MISSING_PNG",
                error_message=f"Godot Pass 2 未產出 lod_report.json（exit_code={pass2_res.exit_code}）",
                log_path=lod_log,
            )

        try:
            raw_report = json.loads(report_json.read_text(encoding="utf-8"))
        except Exception as exc:
            return AdapterResult(
                success=False,
                exit_code=pass2_res.exit_code,
                duration_sec=total_duration,
                error_code="E4002_CAPTURE_MISSING_PNG",
                error_message=f"lod_report.json 解析失敗: {exc}",
                log_path=lod_log,
            )

        # Verify all expected PNG files exist, have valid PNG header, and are non-black
        all_non_black = bool(raw_report.get("all_captures_non_black", True))
        missing_or_corrupt: list[str] = []
        for d in config.distances_m:
            tag = _format_distance_tag(d)
            for suffix in ("shaded", "wire"):
                png_name = f"{slug}_lod_{tag}m_{suffix}.png"
                if not _is_valid_png(out_dir / png_name):
                    missing_or_corrupt.append(png_name)

        if missing_or_corrupt or not all_non_black:
            reason = (
                f"缺少或損毀截圖: {missing_or_corrupt}"
                if missing_or_corrupt
                else "偵測到全黑截圖（all_captures_non_black=False）"
            )
            return AdapterResult(
                success=False,
                exit_code=pass2_res.exit_code,
                duration_sec=total_duration,
                error_code="E4002_CAPTURE_MISSING_PNG",
                error_message=reason,
                log_path=lod_log,
            )

        normalized_snapshots: list[LodSnapshotMetric] = []
        for snap in raw_report.get("snapshots", []):
            d_val = float(snap["distance_m"])
            tag = _format_distance_tag(d_val)
            normalized_snapshots.append(
                LodSnapshotMetric(
                    distance_m=d_val,
                    shaded_png_rel=f"04_godot_verify/{slug}_lod_{tag}m_shaded.png",
                    wireframe_png_rel=f"04_godot_verify/{slug}_lod_{tag}m_wire.png",
                    rendered_triangles=int(snap["rendered_triangles"]),
                    reduction_ratio=float(snap["reduction_ratio"]),
                )
            )

        monotonic = bool(raw_report.get("lod_monotonic_decreasing", False))
        gate_passed = (
            import_errors == 0
            and memory_leaks == 0
            and len(normalized_snapshots) == len(config.distances_m)
            and (monotonic or config.mesh_lod_threshold == 0.0)
        )

        report = GodotLodReport(
            godot_version=str(raw_report.get("godot_version", "4.7.2")),
            import_errors_count=import_errors,
            memory_leaks_count=memory_leaks,
            lod_threshold=float(raw_report.get("lod_threshold", config.mesh_lod_threshold)),
            base_triangles=int(raw_report.get("base_triangles", 0)),
            bound_materials=list(raw_report.get("bound_materials", [])),
            snapshots=normalized_snapshots,
            lod_monotonic_decreasing=monotonic,
            gate_passed=gate_passed,
        )

        if not gate_passed:
            return AdapterResult(
                success=False,
                exit_code=2,
                duration_sec=total_duration,
                data=report,
                error_code="E4003_LOD_NOT_REDUCING",
                error_message="Gate 3 失敗：Godot 4 LOD 面數未隨距離遞減",
                log_path=lod_log,
            )

        return AdapterResult(
            success=True,
            exit_code=0,
            duration_sec=total_duration,
            data=report,
            log_path=lod_log,
        )

    def publish_to_project(
        self,
        delivery_glb: Path,
        manifest: AssetManifest,
        target_project_dir: Path,
        relative_subdir: str = "assets/generated",
    ) -> Path:
        src_glb = Path(delivery_glb)
        if not src_glb.is_file():
            raise FileNotFoundError(f"交付模型不存在: {src_glb}")

        template_path = self._templates_dir / manifest.stage4b_config.import_template
        if not template_path.is_file():
            raise FileNotFoundError(f"找不到 Godot 匯入範本: {template_path}")

        rel_posix = PurePosixPath(relative_subdir.strip("/\\"))
        dest_dir = Path(target_project_dir) / Path(*rel_posix.parts)
        dest_dir.mkdir(parents=True, exist_ok=True)

        dest_glb = dest_dir / f"{manifest.slug}.glb"
        shutil.copy2(src_glb, dest_glb)

        res_source_file = f"res://{(rel_posix / dest_glb.name).as_posix()}"
        gen_lods = "false" if manifest.stage4b_config.disable_lod_for_export else "true"

        tmpl_text = template_path.read_text(encoding="utf-8")
        rendered = (
            tmpl_text.replace("{{SOURCE_FILE}}", res_source_file)
            .replace("{{GENERATE_LODS}}", gen_lods)
        )
        if "{{" in rendered or "}}" in rendered:
            raise ValueError(f"Godot .import 範本替換後仍有未解析佔位符: {template_path}")

        import_file = dest_dir / f"{manifest.slug}.glb.import"
        import_file.write_text(rendered, encoding="utf-8", newline="\n")
        return dest_glb
