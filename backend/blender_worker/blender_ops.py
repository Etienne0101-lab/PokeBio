"""P3DES Blender candidate operations — executed INSIDE Blender.

Invoked as: blender --background --factory-startup --python
blender_ops.py -- <job.json>

Candidate-only: input is a procedural proxy generated here or a
transient working copy fetched by the worker (never stored, never
bundled/redistributed). Outputs land in the job output directory on
the candidate store Volume: candidate GLB, LOD GLBs, render PNG and
a structured result JSON. Nothing here touches production assets.
Compatible with Blender 3.4+ (Debian apt) through 4.x.
"""
import json
import math
import os
import sys

import bmesh
import bpy
from mathutils import Vector

EXECUTABLE_OPS = [
    "inspect_mesh", "analyze_topology", "analyze_normals",
    "generate_lod", "validate_deformation",
    "render_model_turntable", "validate_gltf_export",
]


def mesh_objects():
    return [o for o in bpy.data.objects if o.type == "MESH"]


def armature_objects():
    return [o for o in bpy.data.objects if o.type == "ARMATURE"]


def bbox(objects):
    lo = Vector((1e18, 1e18, 1e18))
    hi = Vector((-1e18, -1e18, -1e18))
    for o in objects:
        for corner in o.bound_box:
            w = o.matrix_world @ Vector(corner)
            lo = Vector(map(min, lo, w))
            hi = Vector(map(max, hi, w))
    if lo.x > hi.x:
        return None
    return {"min": list(lo), "max": list(hi),
            "size": list(hi - lo), "center": list((lo + hi) / 2)}


def tri_count(obj):
    obj.data.calc_loop_triangles()
    return len(obj.data.loop_triangles)


def op_inspect():
    meshes = mesh_objects()
    return {
        "mesh_objects": len(meshes),
        "objects": [{
            "name": o.name,
            "vertices": len(o.data.vertices),
            "polygons": len(o.data.polygons),
            "triangles": tri_count(o),
            "materials": [m.name for m in o.data.materials if m],
            "vertex_groups": len(o.vertex_groups),
            "shape_keys": bool(o.data.shape_keys),
        } for o in meshes],
        "total_vertices": sum(len(o.data.vertices) for o in meshes),
        "total_triangles": sum(tri_count(o) for o in meshes),
        "armatures": [{"name": a.name,
                       "bones": [b.name for b in a.data.bones]}
                      for a in armature_objects()],
        "animations": [a.name for a in bpy.data.actions],
        "bbox": bbox(meshes),
    }


def op_topology():
    per_object = []
    totals = {"nonmanifold_edges": 0, "degenerate_faces": 0,
              "loose_vertices": 0, "boundary_edges": 0}
    for o in mesh_objects():
        bm = bmesh.new()
        bm.from_mesh(o.data)
        nonmanifold = sum(1 for e in bm.edges
                          if len(e.link_faces) > 2)
        boundary = sum(1 for e in bm.edges if len(e.link_faces) == 1)
        degenerate = sum(1 for f in bm.faces
                         if f.calc_area() < 1e-12)
        loose = sum(1 for v in bm.verts if not v.link_faces)
        bm.free()
        per_object.append({
            "name": o.name, "nonmanifold_edges": nonmanifold,
            "boundary_edges": boundary,
            "degenerate_faces": degenerate,
            "loose_vertices": loose})
        totals["nonmanifold_edges"] += nonmanifold
        totals["boundary_edges"] += boundary
        totals["degenerate_faces"] += degenerate
        totals["loose_vertices"] += loose
    totals["per_object"] = per_object
    totals["watertight"] = (totals["nonmanifold_edges"] == 0
                            and totals["boundary_edges"] == 0)
    return totals


def op_normals():
    zero = 0
    faces = 0
    for o in mesh_objects():
        for p in o.data.polygons:
            faces += 1
            if p.normal.length < 1e-9:
                zero += 1
    return {"faces_checked": faces, "zero_length_normals": zero,
            "consistent": zero == 0}


def _select_only(objects):
    for o in bpy.data.objects:
        o.select_set(False)
    for o in objects:
        o.select_set(True)
    if objects:
        bpy.context.view_layer.objects.active = objects[0]


def _export_glb(path, objects):
    _select_only(objects)
    bpy.ops.export_scene.gltf(filepath=path, export_format="GLB",
                              use_selection=True)
    return {"path": os.path.basename(path),
            "bytes": os.path.getsize(path)}


def op_lod(output_dir):
    """Decimated LOD copies of every mesh; originals untouched."""
    results = []
    for label, ratio in (("lod1", 0.5), ("lod2", 0.25)):
        copies = []
        for o in mesh_objects():
            dup = o.copy()
            dup.data = o.data.copy()
            dup.name = f"{o.name}_{label}"
            bpy.context.collection.objects.link(dup)
            mod = dup.modifiers.new(name="p3des_decimate",
                                    type="DECIMATE")
            mod.ratio = ratio
            copies.append(dup)
        # Bake decimation into copy meshes via evaluated depsgraph.
        deps = bpy.context.evaluated_depsgraph_get()
        for dup in copies:
            evaluated = dup.evaluated_get(deps)
            baked = bpy.data.meshes.new_from_object(evaluated)
            old = dup.data
            dup.data = baked
            dup.modifiers.clear()
            bpy.data.meshes.remove(old)
        path = os.path.join(output_dir, f"candidate_{label}.glb")
        info = _export_glb(path, copies)
        info.update({
            "label": label, "ratio": ratio,
            "triangles": sum(tri_count(c) for c in copies)})
        results.append(info)
        for dup in copies:
            bpy.data.objects.remove(dup, do_unlink=True)
    return {"lods": results}


def op_deformation():
    arms = armature_objects()
    meshes = mesh_objects()
    if not arms:
        return {"status": "no_armature",
                "label": "no skeleton present; deformation cannot be "
                         "stress-tested (honest limitation)"}
    if not meshes:
        return {"status": "no_mesh"}
    arm = arms[0]
    bone = arm.pose.bones[len(arm.pose.bones) // 2]
    target = max(meshes, key=lambda o: len(o.data.vertices))
    deps = bpy.context.evaluated_depsgraph_get()

    def coords():
        ev = target.evaluated_get(deps)
        mesh = ev.to_mesh()
        pts = [ev.matrix_world @ v.co for v in mesh.vertices]
        ev.to_mesh_clear()
        return pts

    before = coords()
    saved = bone.rotation_euler.copy()
    bone.rotation_mode = "XYZ"
    bone.rotation_euler.x += 0.5
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()
    after = coords()
    bone.rotation_euler = saved
    bpy.context.view_layer.update()
    if len(before) != len(after) or not before:
        return {"status": "inconclusive",
                "bone_tested": bone.name}
    max_disp = max((a - b).length for a, b in zip(after, before))
    moved = sum(1 for a, b in zip(after, before)
                if (a - b).length > 1e-6)
    return {"status": "tested", "bone_tested": bone.name,
            "rotation_rad": 0.5,
            "vertices_moved": moved,
            "vertices_total": len(before),
            "max_displacement_m": round(max_disp, 6),
            "skinning_responsive": moved > 0}


def op_render(output_dir):
    meshes = mesh_objects()
    box = bbox(meshes)
    if not box:
        return {"status": "no_mesh"}
    center = Vector(box["center"])
    radius = max(box["size"]) / 2 or 1.0
    cam_data = bpy.data.cameras.new("p3des_cam")
    cam = bpy.data.objects.new("p3des_cam", cam_data)
    bpy.context.collection.objects.link(cam)
    direction = Vector((1.0, -1.4, 0.7)).normalized()
    cam.location = center + direction * radius * 3.2
    cam.rotation_euler = (center - cam.location).to_track_quat(
        "-Z", "Y").to_euler()
    light_data = bpy.data.lights.new("p3des_sun", type="SUN")
    light_data.energy = 3.0
    light = bpy.data.objects.new("p3des_sun", light_data)
    light.location = center + Vector((radius * 2, -radius * 2,
                                      radius * 3))
    bpy.context.collection.objects.link(light)
    world = bpy.data.worlds.new("p3des_world")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (
        0.05, 0.07, 0.09, 1.0)
    scene = bpy.context.scene
    scene.world = world
    scene.camera = cam
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 4
    scene.cycles.device = "CPU"
    scene.cycles.use_denoising = False
    scene.render.resolution_x = 320
    scene.render.resolution_y = 320
    scene.render.resolution_percentage = 100
    path = os.path.join(output_dir, "render.png")
    scene.render.filepath = path
    bpy.ops.render.render(write_still=True)
    bpy.data.objects.remove(cam, do_unlink=True)
    bpy.data.objects.remove(light, do_unlink=True)
    return {"status": "rendered", "path": "render.png",
            "bytes": os.path.getsize(path),
            "engine": "CYCLES", "samples": 4,
            "resolution": [320, 320]}


def op_export(output_dir):
    objects = mesh_objects() + armature_objects()
    info = _export_glb(os.path.join(output_dir, "candidate.glb"),
                       objects)
    info["status"] = "exported_candidate_only"
    info["approval_required_for_production"] = True
    return info


def build_procedural_proxy():
    """Original creature proxy: body/head/ears/tail + 2-bone rig.

    Generated geometry only — no Pokemon asset involved.
    """
    bpy.ops.wm.read_factory_settings(use_empty=True)
    mat = bpy.data.materials.new("proxy_body")
    mat.use_nodes = True
    mat.node_tree.nodes["Principled BSDF"].inputs[
        "Base Color"].default_value = (0.9, 0.65, 0.15, 1.0)

    def add(obj):
        obj.data.materials.append(mat)
        return obj

    bpy.ops.mesh.primitive_ico_sphere_add(
        subdivisions=3, radius=0.55, location=(0, 0, 0.62))
    body = add(bpy.context.active_object)
    body.name = "proxy_body"
    body.scale = (1.0, 0.9, 1.1)
    bpy.ops.mesh.primitive_ico_sphere_add(
        subdivisions=3, radius=0.38, location=(0, -0.18, 1.32))
    head = add(bpy.context.active_object)
    head.name = "proxy_head"
    for side in (-1, 1):
        bpy.ops.mesh.primitive_cone_add(
            vertices=12, radius1=0.09, radius2=0.0, depth=0.55,
            location=(0.22 * side, -0.15, 1.82),
            rotation=(0, 0.35 * side, 0))
        ear = add(bpy.context.active_object)
        ear.name = f"proxy_ear_{'l' if side < 0 else 'r'}"
    for i in range(3):
        bpy.ops.mesh.primitive_cone_add(
            vertices=10, radius1=0.13 - 0.03 * i, radius2=0.02,
            depth=0.42,
            location=(0.18 * i, 0.5 + 0.3 * i, 0.55 + 0.32 * i),
            rotation=(math.radians(55), 0, math.radians(-25)))
        tail = add(bpy.context.active_object)
        tail.name = f"proxy_tail_{i}"
    # Two-bone armature with manual weights on the body.
    arm_data = bpy.data.armatures.new("proxy_rig")
    arm = bpy.data.objects.new("proxy_rig", arm_data)
    bpy.context.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    root = arm_data.edit_bones.new("root")
    root.head = (0, 0, 0.1)
    root.tail = (0, 0, 0.85)
    spine = arm_data.edit_bones.new("spine")
    spine.head = (0, 0, 0.85)
    spine.tail = (0, -0.1, 1.45)
    spine.parent = root
    bpy.ops.object.mode_set(mode="OBJECT")
    for obj in mesh_objects():
        root_group = obj.vertex_groups.new(name="root")
        spine_group = obj.vertex_groups.new(name="spine")
        for v in obj.data.vertices:
            w = min(1.0, max(0.0, (v.co.z + obj.location.z - 0.4)
                             / 0.9))
            spine_group.add([v.index], w, "REPLACE")
            root_group.add([v.index], 1.0 - w, "REPLACE")
        mod = obj.modifiers.new(name="proxy_armature",
                                type="ARMATURE")
        mod.object = arm
    bpy.context.view_layer.update()


def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    with open(argv[0], encoding="utf-8") as fh:
        job = json.load(fh)
    output_dir = job["output_dir"]
    os.makedirs(output_dir, exist_ok=True)
    source = job.get("input", {})
    if source.get("kind") == "url":
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=source["path"])
    else:
        build_procedural_proxy()
    ops = [o for o in job.get("operations", [])
           if o in EXECUTABLE_OPS]
    result = {"job_id": job["job_id"], "species": job.get("species"),
              "input_kind": source.get("kind", "procedural"),
              "blender_version": bpy.app.version_string,
              "operations": {}, "candidate_only": True,
              "approval_required_for_production": True}
    dispatch = {
        "inspect_mesh": lambda: op_inspect(),
        "analyze_topology": lambda: op_topology(),
        "analyze_normals": lambda: op_normals(),
        "generate_lod": lambda: op_lod(output_dir),
        "validate_deformation": lambda: op_deformation(),
        "render_model_turntable": lambda: op_render(output_dir),
        "validate_gltf_export": lambda: op_export(output_dir),
    }
    for op in ops:
        try:
            result["operations"][op] = dispatch[op]()
        except Exception as exc:  # per-op honest failure, keep going
            result["operations"][op] = {
                "status": "failed",
                "error": f"{type(exc).__name__}: {exc}"[:2000]}
    if "validate_gltf_export" not in ops:
        # A candidate job always yields a candidate GLB artefact.
        try:
            result["operations"]["validate_gltf_export"] = \
                op_export(output_dir)
        except Exception as exc:
            result["operations"]["validate_gltf_export"] = {
                "status": "failed",
                "error": f"{type(exc).__name__}: {exc}"[:2000]}
    with open(os.path.join(output_dir, "result.json"), "w",
              encoding="utf-8") as fh:
        json.dump(result, fh, indent=1)
    print("P3DES_RESULT", json.dumps(
        {"job_id": job["job_id"],
         "ops": list(result["operations"])}))


if __name__ == "__main__":
    main()
