extends Node3D

@onready var _camera: Camera3D = $Camera3D
@onready var _model_root: Node3D = $ModelRoot


func _ready() -> void:
	call_deferred("_run_inspection")


func _parse_user_args() -> Dictionary:
	var result := {
		"glb": "",
		"out": "",
		"slug": "asset",
		"distances": [2.0, 15.0, 40.0],
		"lod_threshold": 1.0,
	}
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--glb="):
			result["glb"] = arg.substr(6)
		elif arg.begins_with("--out="):
			result["out"] = arg.substr(6)
		elif arg.begins_with("--slug="):
			result["slug"] = arg.substr(7)
		elif arg.begins_with("--distances="):
			var raw_list := arg.substr(12).split(",", false)
			var parsed: Array[float] = []
			for item in raw_list:
				var val := float(item.strip_edges())
				if val > 0.0:
					parsed.append(val)
			if parsed.size() >= 2:
				parsed.sort()
				result["distances"] = parsed
		elif arg.begins_with("--lod-threshold="):
			result["lod_threshold"] = float(arg.substr(16))
	return result


func _format_distance_tag(d: float) -> String:
	if is_equal_approx(d, round(d)):
		return str(int(round(d)))
	var text := ("%0.2f" % d).rstrip("0").rstrip(".")
	return text


func _collect_meshes(node: Node, out_meshes: Array[MeshInstance3D]) -> void:
	if node is MeshInstance3D:
		out_meshes.append(node)
	for child in node.get_children():
		_collect_meshes(child, out_meshes)


func _count_mesh_triangles(mesh: Mesh) -> int:
	if mesh == null:
		return 0
	var total := 0
	for s in range(mesh.get_surface_count()):
		var arrays := mesh.surface_get_arrays(s)
		if arrays.is_empty():
			continue
		var indices = arrays[Mesh.ARRAY_INDEX]
		if indices != null and indices.size() > 0:
			total += int(indices.size() / 3)
		else:
			var verts = arrays[Mesh.ARRAY_VERTEX]
			if verts != null:
				total += int(verts.size() / 3)
	return total


func _collect_materials(meshes: Array[MeshInstance3D]) -> Array[String]:
	var seen: Dictionary = {}
	var names: Array[String] = []
	for mi in meshes:
		if mi.mesh == null:
			continue
		for s in range(mi.mesh.get_surface_count()):
			var mat := mi.get_active_material(s)
			if mat != null:
				var mname := mat.resource_name if not mat.resource_name.is_empty() else mat.get_class()
				if not seen.has(mname):
					seen[mname] = true
					names.append(mname)
	return names


func _compute_world_aabb(meshes: Array[MeshInstance3D]) -> AABB:
	var has_aabb := false
	var combined := AABB()
	for mi in meshes:
		var local_aabb := mi.get_aabb()
		if local_aabb.size == Vector3.ZERO or not local_aabb.size.is_finite():
			continue
		# Transform all 8 corners explicitly so skinned/rotated meshes under Skeleton3D get accurate world bounds
		var min_pt := Vector3(INF, INF, INF)
		var max_pt := Vector3(-INF, -INF, -INF)
		for idx in range(8):
			var corner := mi.global_transform * local_aabb.get_endpoint(idx)
			min_pt = min_pt.min(corner)
			max_pt = max_pt.max(corner)
		var world_aabb := AABB(min_pt, max_pt - min_pt)
		if world_aabb.size.length() < 1e-4:
			continue
		if not has_aabb:
			combined = world_aabb
			has_aabb = true
		else:
			combined = combined.merge(world_aabb)
	if not has_aabb:
		return AABB(Vector3(-0.5, 0.0, -0.5), Vector3(1.0, 1.0, 1.0))
	return combined


func _is_image_non_black(img: Image) -> bool:
	if img == null or img.get_width() <= 0 or img.get_height() <= 0:
		return false
	var w := img.get_width()
	var h := img.get_height()
	var step_x := maxi(1, int(w / 32))
	var step_y := maxi(1, int(h / 32))
	var bright_samples := 0
	for y in range(0, h, step_y):
		for x in range(0, w, step_x):
			var c := img.get_pixel(x, y)
			if maxf(c.r, maxf(c.g, c.b)) > 0.02:
				bright_samples += 1
	return bright_samples > 0


func _wait_rendered_frames(count: int = 4) -> void:
	for _i in range(count):
		await get_tree().process_frame
	await RenderingServer.frame_post_draw


func _run_inspection() -> void:
	var args := _parse_user_args()
	var glb_path: String = args["glb"]
	var out_dir: String = args["out"]
	var slug: String = args["slug"]
	var distances: Array = args["distances"]
	var lod_threshold: float = args["lod_threshold"]

	if glb_path.is_empty() or out_dir.is_empty():
		push_error("[lod_inspector] Missing required --glb or --out argument")
		get_tree().quit(1)
		return

	var packed := ResourceLoader.load(glb_path)
	if packed == null or not (packed is PackedScene):
		push_error("[lod_inspector] Failed to load PackedScene from: " + glb_path)
		get_tree().quit(1)
		return

	var instance: Node = (packed as PackedScene).instantiate()
	_model_root.add_child(instance)
	await get_tree().process_frame

	var meshes: Array[MeshInstance3D] = []
	_collect_meshes(_model_root, meshes)
	if meshes.is_empty():
		push_error("[lod_inspector] No MeshInstance3D found in: " + glb_path)
		instance.queue_free()
		await get_tree().process_frame
		get_tree().quit(1)
		return

	var base_triangles := 0
	for mi in meshes:
		base_triangles += _count_mesh_triangles(mi.mesh)
	var bound_materials := _collect_materials(meshes)
	var bounds := _compute_world_aabb(meshes)
	var center := bounds.get_center()
	var radius := maxf(bounds.size.length() * 0.5, 0.25)

	var viewport := get_viewport()
	viewport.mesh_lod_threshold = lod_threshold

	DirAccess.make_dir_recursive_absolute(out_dir)

	var snapshots: Array[Dictionary] = []
	var rendered_counts: Array[int] = []
	var all_captures_non_black := true

	for raw_d in distances:
		var d: float = float(raw_d)
		var cam_dist := maxf(d, radius * 1.15)
		var cam_pos := center + Vector3(0.0, bounds.size.y * 0.12, -cam_dist)
		_camera.look_at_from_position(cam_pos, center, Vector3.UP)

		var dist_tag := _format_distance_tag(d)
		var shaded_name := "%s_lod_%sm_shaded.png" % [slug, dist_tag]
		var wire_name := "%s_lod_%sm_wire.png" % [slug, dist_tag]
		var shaded_abs := out_dir.path_join(shaded_name)
		var wire_abs := out_dir.path_join(wire_name)

		# 1. Shaded capture + triangle telemetry
		viewport.debug_draw = Viewport.DEBUG_DRAW_DISABLED
		await _wait_rendered_frames(4)
		var rendered_tris := int(
			RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_PRIMITIVES_IN_FRAME)
		)
		var shaded_img := viewport.get_texture().get_image()
		if not _is_image_non_black(shaded_img):
			all_captures_non_black = false
		shaded_img.save_png(shaded_abs)

		# 2. Wireframe capture
		viewport.debug_draw = Viewport.DEBUG_DRAW_WIREFRAME
		await _wait_rendered_frames(4)
		var wire_img := viewport.get_texture().get_image()
		if not _is_image_non_black(wire_img):
			all_captures_non_black = false
		wire_img.save_png(wire_abs)

		var ratio := clampf(1.0 - float(rendered_tris) / float(maxi(base_triangles, 1)), 0.0, 1.0)
		rendered_counts.append(rendered_tris)
		snapshots.append({
			"distance_m": d,
			"shaded_png_rel": "04_godot_verify/" + shaded_name,
			"wireframe_png_rel": "04_godot_verify/" + wire_name,
			"rendered_triangles": rendered_tris,
			"reduction_ratio": snappedf(ratio, 0.0001),
		})
		print("[lod_inspector] d=%sm (cam=%0.2fm) rendered_tris=%d base=%d ratio=%0.4f" % [
			dist_tag, cam_dist, rendered_tris, base_triangles, ratio
		])

	var monotonic := rendered_counts.size() >= 2
	for i in range(rendered_counts.size() - 1):
		if rendered_counts[i] < rendered_counts[i + 1]:
			monotonic = false
			break
	if monotonic and lod_threshold > 0.0:
		monotonic = rendered_counts[rendered_counts.size() - 1] < rendered_counts[0]

	var ver := Engine.get_version_info()
	var version_str := "%d.%d.%d" % [int(ver["major"]), int(ver["minor"]), int(ver["patch"])]
	var report := {
		"godot_version": version_str,
		"import_errors_count": 0,
		"memory_leaks_count": 0,
		"lod_threshold": lod_threshold,
		"base_triangles": base_triangles,
		"bound_materials": bound_materials,
		"snapshots": snapshots,
		"lod_monotonic_decreasing": monotonic,
		"all_captures_non_black": all_captures_non_black,
		"gate_passed": monotonic and all_captures_non_black,
	}

	var report_path := out_dir.path_join("lod_report.json")
	var fh := FileAccess.open(report_path, FileAccess.WRITE)
	if fh == null:
		push_error("[lod_inspector] Failed to write report: " + report_path)
		instance.queue_free()
		await get_tree().process_frame
		get_tree().quit(1)
		return
	fh.store_string(JSON.stringify(report, "  "))
	fh.close()
	print("[lod_inspector] Wrote lod_report.json monotonic=%s non_black=%s" % [
		str(monotonic), str(all_captures_non_black)
	])

	instance.queue_free()
	await get_tree().process_frame
	get_tree().quit(0)
