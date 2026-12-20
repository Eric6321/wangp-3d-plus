"""Blender 4.2.1 headless Stage 2 worker bridging lowpoly_remesher and Gate 1 report."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import traceback

import bpy
from mathutils import Vector


def _parse_args() -> argparse.Namespace:
    argv = sys.argv
    argv = argv[argv.index("--") + 1 :] if "--" in argv else []
    parser = argparse.ArgumentParser(description="Stage 2 headless retopo/bake worker")
    parser.add_argument("--job-json", required=True, help="Path to stage2_job.json")
    return parser.parse_args(argv)


def _inject_remesher_paths(remesher_root: Path) -> None:
    candidates = [
        remesher_root / "scripts" / "blender",
        remesher_root,
    ]
    for path in reversed(candidates):
        path_str = str(path)
        if path.is_dir() and path_str not in sys.path:
            sys.path.insert(0, path_str)


def _find_linked_image(socket, visited: set | None = None):
    """Recursively trace shader node inputs to find an upstream ShaderNodeTexImage."""
    if socket is None or not socket.is_linked:
        return None
    if visited is None:
        visited = set()
    for link in socket.links:
        node = link.from_node
        if node in visited:
            continue
        visited.add(node)
        if node.type == "TEX_IMAGE" and getattr(node, "image", None) is not None:
            return node.image
        for inp in getattr(node, "inputs", ()):
            found = _find_linked_image(inp, visited)
            if found is not None:
                return found
    return None


def _image_is_non_black(image, channel: str | None = None) -> bool:
    """Verify a Blender image (or specific RGB channel) is non-black."""
    if image is None or image.size[0] <= 0 or image.size[1] <= 0:
        return False
    px = list(image.pixels)
    if not px:
        return False
    if channel == "g":
        vals = px[1::4]
        return bool(vals) and max(vals) > 0.01
    rgb = [px[i] for i in range(len(px)) if (i % 4) != 3]
    return bool(rgb) and max(rgb) > 0.01


def _collect_gate1_report(
    budget_limit: int,
    expected_tex_size: int,
    verify_exit_code: int,
) -> dict:
    """Inspect the freshly re-imported baked.glb scene and build Stage2MetricsReport dict."""
    mesh_objs = [o for o in bpy.data.objects if o.type == "MESH"]
    total_tris = 0
    total_verts = 0
    uv_channels = 0
    warnings: list[str] = []

    for obj in mesh_objs:
        mesh = obj.data
        mesh.calc_loop_triangles()
        total_tris += len(mesh.loop_triangles)
        total_verts += len(mesh.vertices)
        uv_channels = max(uv_channels, len(mesh.uv_layers))

    origin_bottom_offset_m = 0.0
    if mesh_objs:
        bpy.context.view_layer.update()
        world_bbox = [mesh_objs[0].matrix_world @ Vector(c) for c in mesh_objs[0].bound_box]
        origin_bottom_offset_m = round(min(v.z for v in world_bbox), 6)

    albedo_img = None
    normal_img = None
    roughness_img = None
    roughness_packed_in_g = False

    for obj in mesh_objs:
        for mat in obj.data.materials:
            if mat is None or not mat.use_nodes or mat.node_tree is None:
                continue
            bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if bsdf is None:
                continue
            albedo_img = albedo_img or _find_linked_image(bsdf.inputs.get("Base Color"))
            normal_img = normal_img or _find_linked_image(bsdf.inputs.get("Normal"))
            rough_sock = bsdf.inputs.get("Roughness")
            if roughness_img is None and rough_sock is not None and rough_sock.is_linked:
                from_node = rough_sock.links[0].from_node
                if from_node.type in ("SEPARATE_COLOR", "SEPRGB"):
                    roughness_packed_in_g = True
                roughness_img = _find_linked_image(rough_sock)

    valid_images = [img for img in bpy.data.images if img.size[0] > 0 and img.size[1] > 0]
    tex_res = (
        [int(valid_images[0].size[0]), int(valid_images[0].size[1])]
        if valid_images
        else [expected_tex_size, expected_tex_size]
    )

    albedo_ok = _image_is_non_black(albedo_img)
    normal_ok = _image_is_non_black(normal_img)
    roughness_ok = _image_is_non_black(
        roughness_img,
        channel="g" if roughness_packed_in_g else None,
    )

    if verify_exit_code != 0:
        warnings.append(f"verify_glb_metrics.py exited with code {verify_exit_code}")
    if total_tris > budget_limit:
        warnings.append(f"triangle_count ({total_tris}) exceeds budget_limit ({budget_limit})")
    if uv_channels < 1:
        warnings.append("missing UV channel on baked mesh")
    if not albedo_ok:
        warnings.append("albedo texture is missing or all-black")
    if not normal_ok:
        warnings.append("normal texture is missing or all-black")
    if not roughness_ok:
        warnings.append("roughness texture is missing or all-black")
    if abs(origin_bottom_offset_m) > 0.02:
        warnings.append(f"origin_bottom_offset_m ({origin_bottom_offset_m:.4f}m) exceeds 0.02m")

    gate_passed = (
        verify_exit_code == 0
        and len(mesh_objs) >= 1
        and total_tris >= 1
        and total_tris <= budget_limit
        and uv_channels >= 1
        and albedo_ok
        and normal_ok
        and roughness_ok
        and abs(origin_bottom_offset_m) <= 0.02
    )

    return {
        "triangle_count": int(total_tris),
        "vertex_count": int(total_verts),
        "budget_limit": int(budget_limit),
        "uv_channels": int(uv_channels),
        "origin_bottom_offset_m": float(origin_bottom_offset_m),
        "albedo_non_black": bool(albedo_ok),
        "normal_non_black": bool(normal_ok),
        "roughness_non_black": bool(roughness_ok),
        "texture_resolution": tex_res,
        "gate_passed": bool(gate_passed),
        "warnings": warnings,
    }


def main() -> None:
    args = _parse_args()
    job_path = Path(args.job_json)
    job = json.loads(job_path.read_text(encoding="utf-8"))

    remesher_root = Path(job["lowpoly_remesher_root"])
    _inject_remesher_paths(remesher_root)

    import retopo_bake_pipeline  # type: ignore[import-not-found]
    import verify_glb_metrics  # type: ignore[import-not-found]

    s2 = job["stage2_config"]
    raw_glb = str(job["raw_glb"])
    baked_glb = str(job["baked_glb"])
    work_blend = str(job["work_blend"])
    report_json = Path(job["report_json"])
    budget_limit = int(job.get("budget_max_triangles", s2.get("budget_max_triangles", 11000)))
    tex_size = int(s2.get("texture_size", 2048))
    target_faces = int(s2.get("target_faces", 5000))
    engine = str(s2.get("remesh_engine", "requad"))

    print(
        f"[stage2_entry] Starting retopo_bake_pipeline: engine={engine}, "
        f"target_faces={target_faces}, tex_size={tex_size}, budget={budget_limit}"
    )

    pipeline_metrics = retopo_bake_pipeline.run_retopo_and_bake(
        input_glb=raw_glb,
        output_glb=baked_glb,
        engine=engine,
        target_faces=target_faces,
        tex_size=tex_size,
        extrusion=0.0,
    )
    print(f"[stage2_entry] Pipeline completed: {json.dumps(pipeline_metrics)}")

    # Save packed .blend before verify_glb_metrics clears scene
    os.makedirs(os.path.dirname(os.path.abspath(work_blend)), exist_ok=True)
    try:
        bpy.ops.file.pack_all()
    except Exception as pack_exc:
        print(f"[stage2_entry] Warning pack_all: {pack_exc}")
    bpy.ops.wm.save_as_mainfile(filepath=work_blend)
    print(f"[stage2_entry] Saved work.blend: {work_blend}")

    # Run official verify_glb_metrics.py against the freshly exported baked.glb
    prev_argv = sys.argv
    verify_exit_code = 0
    try:
        sys.argv = [
            "verify_glb_metrics.py",
            "--",
            "--input",
            baked_glb,
            "--expected-tex-size",
            str(tex_size),
        ]
        verify_glb_metrics.main()
    except SystemExit as exc:
        code = exc.code
        verify_exit_code = int(code) if isinstance(code, int) else (0 if code is None else 1)
    finally:
        sys.argv = prev_argv

    report = _collect_gate1_report(
        budget_limit=budget_limit,
        expected_tex_size=tex_size,
        verify_exit_code=verify_exit_code,
    )
    report_json.parent.mkdir(parents=True, exist_ok=True)
    report_json.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[stage2_entry] Wrote metrics_stage2.json: gate_passed={report['gate_passed']}")

    sys.exit(0 if report["gate_passed"] else 2)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc()
        sys.exit(1)
