"""Blender 4.2.1 headless Stage 2 worker bridging lowpoly_remesher and Gate 1 report."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import traceback

import bpy
import bmesh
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
    extra_warnings: list[str] | None = None,
    check_ground_origin: bool = True,
) -> dict:
    """Inspect the freshly re-imported baked.glb scene and build Stage2MetricsReport dict."""
    mesh_objs = [o for o in bpy.data.objects if o.type == "MESH"]
    total_tris = 0
    total_verts = 0
    uv_channels = 0
    warnings: list[str] = list(extra_warnings or [])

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
    if check_ground_origin and abs(origin_bottom_offset_m) > 0.02:
        warnings.append(f"origin_bottom_offset_m ({origin_bottom_offset_m:.4f}m) exceeds 0.02m")

    origin_ok = (not check_ground_origin) or (abs(origin_bottom_offset_m) <= 0.02)
    gate_passed = (
        verify_exit_code == 0
        and len(mesh_objs) >= 1
        and total_tris >= 1
        and total_tris <= budget_limit
        and uv_channels >= 1
        and albedo_ok
        and normal_ok
        and roughness_ok
        and origin_ok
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


def _prepare_bake_safe_input(raw_glb: str, work_dir: Path) -> tuple[str, list[str], Path | None]:
    """Pre-normalize white meshes (no materials) and pure metallic (>=0.95) materials before Cycles bake."""
    notes: list[str] = []
    bpy.ops.wm.read_homefile(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=raw_glb)

    mesh_objs = [o for o in bpy.data.objects if o.type == "MESH"]
    if not mesh_objs:
        return raw_glb, notes, None

    modified = False
    white_mesh_fixed = False
    metallic_clamped = False

    for obj in mesh_objs:
        if len(obj.data.materials) == 0 or all(m is None for m in obj.data.materials):
            mat = bpy.data.materials.new(name="Mat_PreBake_Neutral")
            mat.use_nodes = True
            bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if bsdf is not None:
                bsdf.inputs["Base Color"].default_value = (0.65, 0.65, 0.65, 1.0)
                bsdf.inputs["Roughness"].default_value = 0.6
                bsdf.inputs["Metallic"].default_value = 0.0
            obj.data.materials.clear()
            obj.data.materials.append(mat)
            white_mesh_fixed = True
            modified = True
            continue

        for mat in obj.data.materials:
            if mat is None or not mat.use_nodes or mat.node_tree is None:
                continue
            bsdf = next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if bsdf is None:
                continue
            metal_inp = bsdf.inputs.get("Metallic")
            if metal_inp is not None and not metal_inp.is_linked and float(metal_inp.default_value) >= 0.95:
                metal_inp.default_value = 0.2
                metallic_clamped = True
                modified = True
            base_inp = bsdf.inputs.get("Base Color")
            if base_inp is not None and not base_inp.is_linked:
                rgba = list(base_inp.default_value)
                if max(rgba[:3]) < 0.02:
                    base_inp.default_value = (0.25, 0.25, 0.25, rgba[3] if len(rgba) > 3 else 1.0)
                    modified = True

    if white_mesh_fixed:
        notes.append("Pre-bake fallback: assigned neutral gray PBR material to untextured white mesh")
    if metallic_clamped:
        notes.append("Pre-bake safety: clamped pure metallic (>=0.95) to 0.2 for non-black Cycles DIFFUSE bake")

    if not modified:
        return raw_glb, notes, None

    temp_glb = work_dir / "_prebake_normalized.glb"
    bpy.ops.export_scene.gltf(
        filepath=str(temp_glb),
        export_format="GLB",
        export_materials="EXPORT",
    )
    print(f"[stage2_entry] Wrote pre-bake normalized input: {temp_glb} ({notes})", flush=True)
    return str(temp_glb), notes, temp_glb


def _configure_cycles_cpu_only(samples: int = 16) -> str:
    """Explicit CPU fallback when Stage2Config.use_optix is False."""
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = False
    print(f"[stage2_entry] Cycles forced to CPU (use_optix=False), samples={samples}")
    return "CPU"


def _count_mesh_tris(obj) -> int:
    obj.data.calc_loop_triangles()
    return len(obj.data.loop_triangles)


def _decimate_object_to_target(obj, target_tris: int, label: str) -> int:
    """Apply Blender C++ COLLAPSE decimate to bring a mesh safely under target_tris."""
    cur_tris = _count_mesh_tris(obj)
    if cur_tris <= target_tris or cur_tris <= 0:
        return cur_tris
    ratio = max(0.02, min(0.98, float(target_tris) / float(cur_tris)))
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    mod = obj.modifiers.new(name=f"Stage2_{label}", type="DECIMATE")
    mod.decimate_type = "COLLAPSE"
    mod.ratio = ratio
    mod.use_collapse_triangulate = True
    bpy.ops.object.modifier_apply(modifier=mod.name)
    bpy.ops.object.shade_smooth()
    after_tris = _count_mesh_tris(obj)
    print(f"[stage2_entry] Decimate ({label}): {cur_tris} -> {after_tris} tris (ratio={ratio:.4f})", flush=True)
    return after_tris


_EXTERNAL_REMESH_TIMEOUT_SEC = 65.0


def _kill_child_remesher_processes(parent_pid: int) -> None:
    """Terminate hung external remesher child processes (e.g. quadwild.exe) of this Blender PID."""
    if os.name != "nt":
        return
    try:
        ps_cmd = (
            f"Get-CimInstance Win32_Process | Where-Object {{ $_.ParentProcessId -eq {parent_pid} }} "
            "| ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
        )
        subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            timeout=10,
        )
    except Exception:
        pass


def _remesh_uniform_voxel_quads(asset_high, desired_tris: int, budget_limit: int):
    """Build a watertight uniform-quad mesh via Blender Voxel Remesh + Smooth + Shrinkwrap.
    Unlike QEM Decimate, uniform quads preserve low-error edges so Godot 4 meshoptimizer
    generates full multi-level LODs (5-6 levels) that trigger cleanly at 2m/12m/35m.
    """
    bbox = [asset_high.matrix_world @ Vector(c) for c in asset_high.bound_box]
    dims = [
        max(v.x for v in bbox) - min(v.x for v in bbox),
        max(v.y for v in bbox) - min(v.y for v in bbox),
        max(v.z for v in bbox) - min(v.z for v in bbox),
    ]
    max_dim = max(max(dims), 0.1)

    lo_vs = max_dim / 120.0
    hi_vs = max_dim / 12.0
    vs = max_dim / 36.0
    best_obj = None
    best_tris = 0

    for _ in range(6):
        cand = asset_high.copy()
        cand.data = asset_high.data.copy()
        cand.name = "Asset_Voxel_Cand"
        cand.data.materials.clear()
        bpy.context.collection.objects.link(cand)
        bpy.ops.object.select_all(action="DESELECT")
        cand.select_set(True)
        bpy.context.view_layer.objects.active = cand

        vmod = cand.modifiers.new(name="Stage2_Voxel", type="REMESH")
        vmod.mode = "VOXEL"
        vmod.voxel_size = vs
        vmod.adaptivity = 0.0
        bpy.ops.object.modifier_apply(modifier=vmod.name)
        tris = _count_mesh_tris(cand)

        if 500 <= tris <= budget_limit:
            if best_obj is None or abs(tris - desired_tris) < abs(best_tris - desired_tris):
                if best_obj is not None:
                    bpy.data.objects.remove(best_obj, do_unlink=True)
                best_obj, best_tris = cand, tris
            else:
                bpy.data.objects.remove(cand, do_unlink=True)
            if 0.72 * desired_tris <= tris <= budget_limit:
                break
        else:
            bpy.data.objects.remove(cand, do_unlink=True)

        if tris > desired_tris:
            lo_vs = vs
            vs = 0.5 * (vs + hi_vs)
        else:
            hi_vs = vs
            vs = 0.5 * (lo_vs + vs)

    if best_obj is None:
        return _run_decimate_fallback(asset_high, max(desired_tris // 2, 500), budget_limit)

    best_obj.name = "Asset_Low"
    bpy.ops.object.select_all(action="DESELECT")
    best_obj.select_set(True)
    bpy.context.view_layer.objects.active = best_obj

    smod = best_obj.modifiers.new(name="Stage2_Smooth", type="SMOOTH")
    smod.factor = 0.5
    smod.iterations = 2
    bpy.ops.object.modifier_apply(modifier=smod.name)

    swmod = best_obj.modifiers.new(name="Stage2_Shrinkwrap", type="SHRINKWRAP")
    swmod.target = asset_high
    swmod.wrap_method = "NEAREST_SURFACEPOINT"
    bpy.ops.object.modifier_apply(modifier=swmod.name)

    bpy.ops.object.shade_smooth()
    out_tris = _count_mesh_tris(best_obj)
    out_quads = sum(1 for p in best_obj.data.polygons if len(p.vertices) == 4)
    print(
        f"[stage2_entry] Uniform Voxel+Shrinkwrap quads ready: tris={out_tris}, quads={out_quads}, voxel_size={vs:.4f}",
        flush=True,
    )
    return best_obj, out_quads, out_tris


def _run_decimate_fallback(asset_high, target_faces: int, budget_limit: int):
    """Fast, guaranteed non-hanging fallback when external remeshers fail."""
    asset_low = asset_high.copy()
    asset_low.data = asset_high.data.copy()
    asset_low.name = "Asset_Low"
    asset_low.data.materials.clear()
    bpy.context.collection.objects.link(asset_low)

    desired_tris = min(max(target_faces * 2, 1000), int(budget_limit * 0.90)) if budget_limit >= 1000 else max(target_faces * 2, 500)
    out_tris = _decimate_object_to_target(asset_low, desired_tris, "DecimateFallback")
    out_quads = sum(1 for p in asset_low.data.polygons if len(p.vertices) == 4)
    return asset_low, out_quads, out_tris


def _clean_mesh_for_godot_lod(obj) -> None:
    """Repair invalid mesh datablocks and weld split vertices so Godot meshoptimizer builds LODs."""
    obj.data.validate(verbose=False)
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.remove_doubles(threshold=0.0002)
    bpy.ops.mesh.delete_loose()
    bpy.ops.mesh.normals_make_consistent(inside=False)
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.shade_smooth()


def _install_safe_retopology_wrapper(retopo_mod, budget_limit: int, extra_warnings: list[str]) -> None:
    """Wrap step_b_retopology without modifying lowpoly_remesher:
    1) Pre-decimate >45k-tri inputs on a proxy copy so external remeshers don't choke on 300k-tri meshes,
       while keeping the full-resolution Asset_High untouched for Cycles OPTIX baking.
    2) Watchdog kills hung child remesher processes (e.g. quadwild.exe) after 65s so fallback runs cleanly.
    3) Supports guaranteed 'decimate' final fallback and post-retopo budget convergence.
    """
    orig_step_b = retopo_mod.step_b_retopology
    max_retopo_input_tris = 45000

    def _wrapped_step_b(asset_high, engine, target_faces):
        t_step = time.perf_counter()
        if engine == "decimate":
            desired_tris = min(max(target_faces * 2, 1000), int(budget_limit * 0.90)) if budget_limit >= 1000 else max(target_faces * 2, 500)
            print(f"[stage2_entry] Running uniform voxel-quad fallback (desired_tris={desired_tris}, budget={budget_limit})...", flush=True)
            asset_low, out_quads, out_tris = _remesh_uniform_voxel_quads(asset_high, desired_tris, budget_limit)
            print(
                f"[stage2_entry] Uniform fallback finished in {time.perf_counter() - t_step:.1f}s (out_tris={out_tris})",
                flush=True,
            )
            return asset_low, out_quads, out_tris

        high_tris = _count_mesh_tris(asset_high)
        retopo_source = asset_high
        proxy_obj = None

        if high_tris > max_retopo_input_tris:
            print(
                f"[stage2_entry] High-poly ({high_tris} tris) exceeds {max_retopo_input_tris}; "
                "building decimated retopo proxy while keeping full Asset_High for baking",
                flush=True,
            )
            proxy_obj = asset_high.copy()
            proxy_obj.data = asset_high.data.copy()
            proxy_obj.name = "Asset_Retopo_Proxy"
            bpy.context.collection.objects.link(proxy_obj)
            _clean_mesh_for_godot_lod(proxy_obj)
            _decimate_object_to_target(proxy_obj, max_retopo_input_tris, "PreRetopoProxy")
            retopo_source = proxy_obj

        done_ev = threading.Event()
        timed_out = [False]
        blender_pid = os.getpid()

        def _watchdog() -> None:
            if not done_ev.wait(timeout=_EXTERNAL_REMESH_TIMEOUT_SEC):
                timed_out[0] = True
                print(
                    f"[stage2_entry] Watchdog: remesher '{engine}' exceeded {_EXTERNAL_REMESH_TIMEOUT_SEC:.0f}s; "
                    "killing hung child process to trigger fallback",
                    flush=True,
                )
                _kill_child_remesher_processes(blender_pid)

        wd_thread = None
        if engine in ("requad", "autoremesher"):
            wd_thread = threading.Thread(target=_watchdog, daemon=True)
            wd_thread.start()

        try:
            print(f"[stage2_entry] Running remesher '{engine}' (target_faces={target_faces})...", flush=True)
            asset_low, out_quads, out_tris = orig_step_b(retopo_source, engine, target_faces)
            done_ev.set()
            if timed_out[0]:
                raise TimeoutError(f"Remesher '{engine}' timed out after {_EXTERNAL_REMESH_TIMEOUT_SEC:.0f}s")
            print(
                f"[stage2_entry] Remesher '{engine}' finished in {time.perf_counter() - t_step:.1f}s "
                f"(out_tris={out_tris}, budget={budget_limit})",
                flush=True,
            )
        finally:
            done_ev.set()
            if wd_thread is not None:
                wd_thread.join(timeout=2.0)
            if proxy_obj is not None and proxy_obj.name in bpy.data.objects:
                bpy.data.objects.remove(proxy_obj, do_unlink=True)

        actual_tris = _count_mesh_tris(asset_low)
        if budget_limit > 0 and actual_tris > budget_limit and budget_limit >= 1000:
            safe_target = max(500, int(budget_limit * 0.88))
            bpy.data.objects.remove(asset_low, do_unlink=True)
            asset_low, out_quads, out_tris = _remesh_uniform_voxel_quads(asset_high, safe_target, budget_limit)
            extra_warnings.append(
                f"Post-retopo uniform voxel-quad convergence applied: {actual_tris} -> {out_tris} tris (budget={budget_limit})"
            )

        _clean_mesh_for_godot_lod(asset_low)
        out_tris = _count_mesh_tris(asset_low)
        out_quads = sum(1 for p in asset_low.data.polygons if len(p.vertices) == 4)
        return asset_low, out_quads, out_tris

    retopo_mod.step_b_retopology = _wrapped_step_b


def _measure_uv_split_ratio(obj) -> tuple[int, int, float]:
    """Return (unique_3d_verts, split_uv_verts, split_ratio) for active UV layer."""
    mesh = obj.data
    base_verts = len(mesh.vertices)
    if base_verts == 0 or not mesh.uv_layers:
        return base_verts, base_verts, 1.0
    uv_data = mesh.uv_layers.active.data
    unique_uv_verts = {
        (loop.vertex_index, round(float(uv_data[loop.index].uv.x), 3), round(float(uv_data[loop.index].uv.y), 3))
        for loop in mesh.loops
    }
    uv_verts = len(unique_uv_verts)
    return base_verts, uv_verts, float(uv_verts) / float(base_verts)


def _install_lod_friendly_uv_wrapper(retopo_mod, extra_warnings: list[str]) -> None:
    """Prevent hard-surface Smart UV fragmentation (>1.65x UV vertex splits) that blocks Godot meshoptimizer LODs."""
    orig_step_c = retopo_mod.step_c_smart_uv

    def _wrapped_step_c(asset_low) -> None:
        orig_step_c(asset_low)
        base_v, uv_v, ratio = _measure_uv_split_ratio(asset_low)
        print(
            f"[stage2_entry] Step C UV check: base_verts={base_v}, uv_verts={uv_v}, split_ratio={ratio:.2f}",
            flush=True,
        )
        if ratio <= 1.65:
            return

        # Re-unwrap with clean 4-quadrant spatial seams (X-mid & Z-mid) so hard-surface meshes
        # get contiguous non-overlapping UV islands with low split_ratio (~1.1-1.3) for Godot LODs.
        bpy.ops.object.select_all(action="DESELECT")
        asset_low.select_set(True)
        bpy.context.view_layer.objects.active = asset_low
        bpy.ops.object.mode_set(mode="EDIT")
        bm = bmesh.from_edit_mesh(asset_low.data)
        bm.faces.ensure_lookup_table()
        centers = [f.calc_center_median() for f in bm.faces]
        if centers:
            x_mid = 0.5 * (min(c.x for c in centers) + max(c.x for c in centers))
            z_mid = 0.5 * (min(c.z for c in centers) + max(c.z for c in centers))
            f_grp = {
                f.index: ((1 if c.x >= x_mid else 0) + (2 if c.z >= z_mid else 0))
                for f, c in zip(bm.faces, centers)
            }
            for e in bm.edges:
                e.seam = (
                    len(e.link_faces) == 2
                    and f_grp[e.link_faces[0].index] != f_grp[e.link_faces[1].index]
                )
            bmesh.update_edit_mesh(asset_low.data)
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.unwrap(method="CONFORMAL", margin=0.006)
        bpy.ops.uv.pack_islands(margin=0.006)
        bpy.ops.object.mode_set(mode="OBJECT")

        _, uv_v2, ratio2 = _measure_uv_split_ratio(asset_low)
        print(
            f"[stage2_entry] LOD-friendly UV (4-quadrant spatial seams): uv_verts={uv_v2}, split_ratio={ratio2:.2f}",
            flush=True,
        )
        extra_warnings.append(
            f"LOD-friendly UV unwrap applied (split_ratio {ratio:.2f} -> {ratio2:.2f}) for Godot meshoptimizer"
        )

    retopo_mod.step_c_smart_uv = _wrapped_step_c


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
    primary_engine = str(s2.get("remesh_engine", "requad")).lower()
    use_optix = bool(s2.get("use_optix", True))
    auto_extrusion = bool(s2.get("auto_extrusion", True))
    ground_to_origin = bool(s2.get("ground_to_origin", True))
    face_negative_y = bool(s2.get("face_negative_y", True))

    fallback_raw = job.get("remesh_fallback_order") or []
    engine_candidates: list[str] = [primary_engine]
    for eng in fallback_raw:
        e_norm = str(eng).lower()
        if e_norm not in engine_candidates:
            engine_candidates.append(e_norm)
    if "decimate" not in engine_candidates:
        engine_candidates.append("decimate")

    if not use_optix:
        retopo_bake_pipeline.configure_cycles_gpu = _configure_cycles_cpu_only

    if not ground_to_origin:
        orig_set_origin = retopo_bake_pipeline.set_origin_to_bottom_center
        retopo_bake_pipeline.set_origin_to_bottom_center = (
            lambda obj, ground_to_world_origin=True: orig_set_origin(obj, ground_to_world_origin=False)
        )

    extrusion_val = 0.0 if auto_extrusion else 0.015
    effective_raw_glb, extra_warnings, temp_prebake_glb = _prepare_bake_safe_input(raw_glb, report_json.parent)
    _install_safe_retopology_wrapper(retopo_bake_pipeline, budget_limit, extra_warnings)
    _install_lod_friendly_uv_wrapper(retopo_bake_pipeline, extra_warnings)

    print(
        f"[stage2_entry] Starting retopo_bake_pipeline: engines={engine_candidates}, "
        f"target_faces={target_faces}, tex_size={tex_size}, budget={budget_limit}, "
        f"use_optix={use_optix}, auto_extrusion={auto_extrusion}, ground={ground_to_origin}, face_neg_y={face_negative_y}",
        flush=True,
    )

    pipeline_metrics = None
    last_exc: Exception | None = None
    used_engine = primary_engine
    try:
        for eng in engine_candidates:
            try:
                pipeline_metrics = retopo_bake_pipeline.run_retopo_and_bake(
                    input_glb=effective_raw_glb,
                    output_glb=baked_glb,
                    engine=eng,
                    target_faces=target_faces,
                    tex_size=tex_size,
                    extrusion=extrusion_val,
                )
                used_engine = eng
                if eng != primary_engine:
                    extra_warnings.append(f"Remesh engine fallback used: '{primary_engine}' failed -> succeeded with '{eng}'")
                break
            except Exception as exc:
                last_exc = exc
                print(f"[stage2_entry] Engine '{eng}' failed: {exc}")
        if pipeline_metrics is None:
            raise last_exc or RuntimeError("All remesh engines failed")
    finally:
        if temp_prebake_glb is not None and temp_prebake_glb.is_file():
            try:
                temp_prebake_glb.unlink()
            except OSError:
                pass

    print(f"[stage2_entry] Pipeline completed ({used_engine}): {json.dumps(pipeline_metrics)}", flush=True)

    if face_negative_y:
        # Ensure active mesh has clean applied rotation (Blender -Y forward -> glTF +Z -> Godot -Z)
        for obj in [o for o in bpy.data.objects if o.type == "MESH"]:
            bpy.ops.object.select_all(action="DESELECT")
            obj.select_set(True)
            bpy.context.view_layer.objects.active = obj
            bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)

    # Save packed .blend before verify_glb_metrics clears scene
    os.makedirs(os.path.dirname(os.path.abspath(work_blend)), exist_ok=True)
    try:
        bpy.ops.file.pack_all()
    except Exception as pack_exc:
        print(f"[stage2_entry] Warning pack_all: {pack_exc}")
    bpy.ops.wm.save_as_mainfile(filepath=work_blend)
    print(f"[stage2_entry] Saved work.blend: {work_blend}", flush=True)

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
        extra_warnings=extra_warnings,
        check_ground_origin=ground_to_origin,
    )
    report_json.parent.mkdir(parents=True, exist_ok=True)
    report_json.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"[stage2_entry] Wrote metrics_stage2.json: gate_passed={report['gate_passed']}", flush=True)

    sys.exit(0 if report["gate_passed"] else 2)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc()
        sys.exit(1)
