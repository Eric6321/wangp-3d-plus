"""Standalone Python 3.11 CUDA venv worker for UniRig two-stage skeleton + skinning inference."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import traceback


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="UniRig two-stage inference CLI worker")
    parser.add_argument("--job-json", required=True, help="Path to stage3_unirig_job.json")
    return parser.parse_args()


def _is_cuda_oom(text: str) -> bool:
    lower = text.lower()
    return "cuda out of memory" in lower or "outofmemoryerror" in lower or "[unirig_cuda_oom]" in lower


def _run_step(cmd: list[str], cwd: Path, env: dict[str, str], step_name: str) -> None:
    print(f"[unirig_worker] Running {step_name}: {' '.join(cmd)}", flush=True)
    proc = subprocess.run(
        cmd,
        cwd=str(cwd),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.stdout:
        print(proc.stdout, flush=True)
    if _is_cuda_oom(proc.stdout or ""):
        print("[UNIRIG_CUDA_OOM] CUDA out of memory detected during UniRig inference", flush=True)
        sys.exit(3)
    if proc.returncode != 0:
        raise RuntimeError(f"UniRig step '{step_name}' failed with exit_code={proc.returncode}")


def main() -> None:
    args = _parse_args()
    job = json.loads(Path(args.job_json).read_text(encoding="utf-8"))

    input_glb = Path(job["input_glb"]).resolve()
    output_fbx = Path(job["output_fbx"]).resolve()
    unirig_repo_root = Path(job["unirig_repo_root"]).resolve()
    work_dir = Path(job.get("work_dir", output_fbx.parent)).resolve()
    seed = int(job.get("seed", 42))

    if not input_glb.is_file():
        raise FileNotFoundError(f"Input lowpoly GLB not found: {input_glb}")
    if not unirig_repo_root.is_dir():
        raise FileNotFoundError(f"UniRig repository root not found: {unirig_repo_root}")

    work_dir.mkdir(parents=True, exist_ok=True)
    output_fbx.parent.mkdir(parents=True, exist_ok=True)

    random.seed(seed)
    env = os.environ.copy()
    env["PYTHONHASHSEED"] = str(seed)

    run_py = unirig_repo_root / "run.py"
    if not run_py.is_file():
        raise FileNotFoundError(f"UniRig entry script not found: {run_py}")

    skeleton_fbx = work_dir / f"{input_glb.stem}_skeleton.fbx"
    skin_fbx = work_dir / f"{input_glb.stem}_skin.fbx"

    # Stage 1: Skeleton Tree GPT prediction
    _run_step(
        [
            sys.executable,
            str(run_py),
            "--task",
            "configs/task/quick_inference_skeleton_articulationxl_ar_256.yaml",
            "--seed",
            str(seed),
            "--input",
            str(input_glb),
            "--output",
            str(skeleton_fbx),
        ],
        cwd=unirig_repo_root,
        env=env,
        step_name="skeleton_inference",
    )

    # Stage 2: Bone-Point Cross Attention skinning prediction
    _run_step(
        [
            sys.executable,
            str(run_py),
            "--task",
            "configs/task/quick_inference_skin.yaml",
            "--seed",
            str(seed),
            "--input",
            str(skeleton_fbx),
            "--output",
            str(skin_fbx),
        ],
        cwd=unirig_repo_root,
        env=env,
        step_name="skin_inference",
    )

    # Stage 3: Merge mesh + skeleton + skin weights into output_fbx
    merge_py = unirig_repo_root / "src" / "inference" / "merge.py"
    if merge_py.is_file():
        _run_step(
            [
                sys.executable,
                str(merge_py),
                "--source",
                str(skin_fbx),
                "--target",
                str(input_glb),
                "--output",
                str(output_fbx),
            ],
            cwd=unirig_repo_root,
            env=env,
            step_name="merge_rig",
        )
    elif skin_fbx.is_file():
        output_fbx.write_bytes(skin_fbx.read_bytes())

    if not output_fbx.is_file() or output_fbx.stat().st_size <= 0:
        raise RuntimeError(f"UniRig finished but output FBX is missing or empty: {output_fbx}")

    print(
        f"[unirig_worker] Completed successfully: {output_fbx} ({output_fbx.stat().st_size} bytes)",
        flush=True,
    )


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as exc:
        if _is_cuda_oom(str(exc)):
            print("[UNIRIG_CUDA_OOM] CUDA out of memory exception caught", flush=True)
            sys.exit(3)
        traceback.print_exc()
        sys.exit(1)
