"""Blender 4.2.1 headless Gate 2 verifier for manually edited / Auto-Rig Pro GLB exports."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import traceback

import bpy

# Reuse identical Gate 2 inspection routines from sibling normalize_rig_for_godot.py
_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from normalize_rig_for_godot import _collect_scene_objects, _inspect_gate2, _reset_scene  # noqa: E402


def _parse_args() -> argparse.Namespace:
    argv = sys.argv
    argv = argv[argv.index("--") + 1 :] if "--" in argv else []
    parser = argparse.ArgumentParser(description="Gate 2 verifier for manually rigged GLB")
    parser.add_argument("--job-json", required=True, help="Path to stage3b_manual_verify_job.json")
    return parser.parse_args(argv)


def main() -> None:
    args = _parse_args()
    job = json.loads(Path(args.job_json).read_text(encoding="utf-8"))

    rigged_glb = Path(job["rigged_glb"])
    report_json = Path(job["report_json"])
    engine_used = str(job.get("engine_used", "manual_blender"))
    seed_used = int(job.get("seed_used", 0))

    _reset_scene()
    bpy.ops.import_scene.gltf(filepath=str(rigged_glb))

    armatures, meshes = _collect_scene_objects()

    report = _inspect_gate2(
        armatures,
        meshes,
        engine_used=engine_used,
        seed_used=seed_used,
        is_manual_edited=True,
    )

    report_json.parent.mkdir(parents=True, exist_ok=True)
    report_json.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[verify_manual_rig] Wrote rig_report.json: gate_passed={report['gate_passed']}")
    sys.exit(0 if report["gate_passed"] else 2)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc()
        sys.exit(1)
